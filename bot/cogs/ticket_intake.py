"""Metadata-only intake alerts for the existing native and external support systems."""
from __future__ import annotations

import asyncio
import datetime as dt
import logging
import re

import discord
from discord.ext import commands, tasks

from glinfra.config import base_name
from ..logic.tickets import CATEGORIES

log = logging.getLogger(__name__)
PREFIX = "ticket-alert:v1:"
RECOVERY = "GL ticket intake recovery 2026-12-03"
LABELS = {label.casefold().replace(" ", "-") for _, label in CATEGORIES.values()}


def native_name(name: str) -> bool:
    m = re.fullmatch(r"ticket-\d{4,}-(.+)", name.casefold().replace(" ", "-"))
    return bool(m and m.group(1) in LABELS)


def native_scope(name: str, parent_id: int, expected_parent: int, kind: int,
                 archived: bool, invitable: bool) -> bool:
    return parent_id == expected_parent and kind == 12 and not archived and not invitable and native_name(name)


def external_scope(name: str, category: str, everyone_view: bool, verified_view: bool) -> bool:
    return category == "SUPPORT CENTER" and bool(re.fullmatch(r"ticket-[a-z0-9][a-z0-9-]{0,80}", name.casefold())) and not everyone_view and not verified_view


def alert_text(guild_id: int, channel_id: int) -> str:
    stamp = int(discord.utils.snowflake_time(channel_id).timestamp())
    return ("Gyuki Labs — new support ticket\n"
            f"Open the original private ticket: https://discord.com/channels/{guild_id}/{channel_id}\n"
            f"Created <t:{stamp}:f>. Staff review requested. No ticket content or attachment is included.")


class TicketIntake(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.lock = asyncio.Lock()
        self.health = "Not checked"
        self.reconcile.start()

    def cog_unload(self):
        self.reconcile.cancel()

    def state_key(self, ticket_id, destination):
        return f"{PREFIX}{ticket_id}:{destination}"

    async def get_state(self, ticket_id, destination):
        row = await self.bot.db.one("SELECT value FROM feed_state WHERE key=?", self.state_key(ticket_id, destination))
        return row["value"] if row else None

    async def put_state(self, ticket_id, destination, value):
        await self.bot.db.run("INSERT OR REPLACE INTO feed_state(key,value) VALUES (?,?)",
                              self.state_key(ticket_id, destination), value)

    def private_log(self, guild):
        ch = self.bot.channel("ticket_logs")
        verified = self.bot.role("Verified")
        if not isinstance(ch, discord.TextChannel) or ch.guild.id != guild.id or ch.category is None or ch.category.name != "PRIVATE STAFF" or ch.is_nsfw():
            return None
        if verified is None or ch.permissions_for(guild.default_role).view_channel or ch.permissions_for(verified).view_channel:
            return None
        staff_names = set(self.bot.cfg["roles"]["staff"]) | {"Founder", "Administrator"}
        for role in guild.roles:
            if role.is_default() or role.name in staff_names or role in guild.me.roles:
                continue
            if ch.permissions_for(role).view_channel:
                return None
        for target, overwrite in ch.overwrites.items():
            if isinstance(target, discord.Member) and overwrite.view_channel is True:
                if target.id not in (guild.owner_id, guild.me.id) and not self.bot.has_any(target, "staff"):
                    return None
        perms = ch.permissions_for(guild.me)
        return ch if perms.view_channel and perms.read_message_history and perms.send_messages else None

    async def deliver(self, guild, channel_id, staff_log, previous):
        marker = f"GL ticket alert v1 {channel_id}"
        link = f"https://discord.com/channels/{guild.id}/{channel_id}"
        # The verified incident recovery on Dec 3 sent both destinations once.
        if any(m.author.id == self.bot.user.id and RECOVERY in (m.content or "") and
               f"<#{channel_id}>" in (m.content or "") for m in previous):
            await self.put_state(channel_id, "staff", "sent")
            await self.put_state(channel_id, "owner", "sent")
            return True
        content = marker + "\n" + alert_text(guild.id, channel_id)
        staff_ok = await self.get_state(channel_id, "staff") == "sent"
        if not staff_ok and staff_log is not None:
            if any(m.author.id == self.bot.user.id and (m.content or "").startswith(marker+"\n") for m in previous):
                staff_ok = True
            else:
                try:
                    sent = await staff_log.send(content, allowed_mentions=discord.AllowedMentions.none())
                    staff_ok = sent.author.id == self.bot.user.id and sent.content == content
                except discord.HTTPException:
                    log.warning("GYUKI_TICKET_STAFF_ALERT_FAILED")
            if staff_ok:
                await self.put_state(channel_id, "staff", "sent")
        owner_state = await self.get_state(channel_id, "owner")
        if owner_state == "sent":
            return staff_ok
        now = int(dt.datetime.now(dt.timezone.utc).timestamp())
        if owner_state and owner_state.startswith("retry:") and int(owner_state.split(":",1)[1]) > now:
            return False
        try:
            owner = guild.owner or await self.bot.fetch_user(guild.owner_id)
            if owner.id != guild.owner_id:
                raise RuntimeError("Owner mismatch")
            sent = await owner.send(alert_text(guild.id, channel_id), allowed_mentions=discord.AllowedMentions.none())
            if sent.author.id != self.bot.user.id or link not in sent.content:
                raise RuntimeError("DM response verification failed")
            await self.put_state(channel_id, "owner", "sent")
            log.info("GYUKI_TICKET_OWNER_ALERT_OK")
            return staff_ok
        except (discord.HTTPException, RuntimeError):
            await self.put_state(channel_id, "owner", f"retry:{now+1800}")
            log.warning("GYUKI_TICKET_OWNER_ALERT_FAILED")
            return False

    async def scan_once(self):
        async with self.lock:
            guild = self.bot.guild
            parent = self.bot.channel("tickets")
            verified = self.bot.role("Verified")
            if guild is None or not isinstance(parent, discord.TextChannel) or parent.category is None or parent.category.name != "SUPPORT CENTER" or verified is None:
                raise RuntimeError("Ticket parent unavailable")
            staff_log = self.private_log(guild)
            previous = [m async for m in staff_log.history(limit=100)] if staff_log else []
            channels, threads = await asyncio.gather(guild.fetch_channels(), guild.active_threads())
            candidates = {t.id for t in threads if native_scope(t.name, t.parent_id, parent.id, t.type.value,
                                                                  t.archived, t.invitable)}
            for ch in channels:
                if isinstance(ch, discord.TextChannel) and ch.category and external_scope(
                        ch.name, ch.category.name, ch.permissions_for(guild.default_role).view_channel,
                        ch.permissions_for(verified).view_channel):
                    candidates.add(ch.id)
            if len(candidates) > 100:
                raise RuntimeError("Too many active tickets")
            success = True
            for ticket_id in sorted(candidates):
                try:
                    success = (await self.deliver(guild, ticket_id, staff_log, previous)) and success
                except Exception as exc:
                    log.warning("GYUKI_TICKET_ALERT_FAILED %s", type(exc).__name__)
                    success = False
            self.health = "OK" if success else "Delivery needs review"
            log.info("GYUKI_TICKET_INTAKE_CHECK %s active=%d", "OK" if success else "INCOMPLETE", len(candidates))

    @tasks.loop(minutes=3)
    async def reconcile(self):
        try:
            await self.scan_once()
        except Exception as exc:
            self.health = "Failed"
            log.warning("GYUKI_TICKET_INTAKE_FAILED %s", type(exc).__name__)

    @reconcile.before_loop
    async def wait_ready(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(TicketIntake(bot))
