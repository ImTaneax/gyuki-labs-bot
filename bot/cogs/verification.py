"""Assign the existing Verified role only after Discord membership screening."""
from __future__ import annotations

import asyncio
import logging

import discord
from discord.ext import commands, tasks
from glinfra.config import base_name

log = logging.getLogger("gyuki.verification")
SCREENING = "MEMBER_VERIFICATION_GATE_ENABLED"


def eligible(member, role) -> bool:
    return not member.bot and member.pending is False and role not in member.roles


def safe_role(guild):
    roles = [r for r in guild.roles if r.name == "Verified"]
    if SCREENING not in guild.features or len(roles) != 1 or guild.me is None:
        return None
    role = roles[0]
    # Verified must be an ordinary, non-managed role; never create or elevate it.
    if role.managed or role.permissions.value != 0 or not guild.me.guild_permissions.manage_roles or role >= guild.me.top_role:
        return None
    # Guard the private staff category and its children, plus private ticket channels.
    for ch in guild.channels:
        category = getattr(ch, "category", None)
        protected = (base_name(ch.name).casefold().replace(" ", "-") == "private-staff"
                     or (category and base_name(category.name).casefold().replace(" ", "-") == "private-staff")
                     or base_name(ch.name).casefold().replace(" ", "-").startswith("ticket-"))
        if protected and ch.permissions_for(role).view_channel:
            return None
    return role


class Verification(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.lock = asyncio.Lock()
        self.health = "Not checked"
        self.reconcile.start()

    def cog_unload(self):
        self.reconcile.cancel()

    async def grant(self, member, role):
        if not eligible(member, role):
            return False
        # Re-read Discord state immediately before role mutation.
        current = await member.guild.fetch_member(member.id)
        if not eligible(current, role):
            return False
        if safe_role(member.guild) != role:
            raise RuntimeError("Verification configuration changed")
        await current.add_roles(role, reason="Gyuki Labs: Discord membership screening complete")
        confirmed = await member.guild.fetch_member(member.id)
        if role not in confirmed.roles or confirmed.pending is not False:
            raise RuntimeError("Verified role readback failed")
        return True

    async def handle(self, member):
        if member.guild.id != self.bot.guild_id or member.bot or member.pending is not False:
            return
        async with self.lock:
            role = safe_role(member.guild)
            if role is None:
                self.health = "Blocked: screening, role safety or Manage Roles"
                return
            try:
                if await self.grant(member, role):
                    log.info("GYUKI_VERIFIED_GRANT_OK")
            except discord.HTTPException:
                self.health = "Grant failed; reconciliation will retry"
                log.warning("GYUKI_VERIFIED_GRANT_FAILED")
            except RuntimeError:
                self.health = "Verification configuration or readback failed"
                log.warning("GYUKI_VERIFIED_READBACK_FAILED")

    @commands.Cog.listener()
    async def on_member_join(self, member):
        # Discord can dispatch a completed join directly; never assign to pending joins.
        await self.handle(member)

    @commands.Cog.listener()
    async def on_member_update(self, before, after):
        if before.pending is True and after.pending is False:
            await self.handle(after)

    @tasks.loop(minutes=10)
    async def reconcile(self):
        guild = self.bot.guild
        if guild is None:
            return
        async with self.lock:
            role = safe_role(guild)
            if role is None:
                self.health = "Blocked: screening, role safety or Manage Roles"
                log.warning("GYUKI_VERIFIED_RECONCILE_BLOCKED")
                return
            checked = assigned = pending = failed = 0
            try:
                async for member in guild.fetch_members(limit=None):
                    if member.bot:
                        continue
                    checked += 1
                    if member.pending is not False:
                        pending += 1
                        continue
                    if role in member.roles:
                        continue
                    try:
                        assigned += int(await self.grant(member, role))
                    except (discord.HTTPException, RuntimeError):
                        failed += 1
                self.health = "OK" if not failed else "Incomplete"
                log.info("GYUKI_VERIFIED_RECONCILE checked=%d assigned=%d pending=%d failed=%d", checked, assigned, pending, failed)
            except discord.HTTPException:
                self.health = "Member listing unavailable"
                log.warning("GYUKI_VERIFIED_LIST_FAILED")

    @reconcile.before_loop
    async def wait_ready(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Verification(bot))
