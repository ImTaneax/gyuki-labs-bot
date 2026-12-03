"""Privacy, health checks and status heartbeat."""
from __future__ import annotations

import datetime as dt
import asyncio
import platform
import logging
import math
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ..app import embed, staff_only
from ..logic.command_guide import guide_fields, WORKSHOP
from ..logic.backup import snapshot

log = logging.getLogger(__name__)

# Existing bot-authored, owner-approved managed guides. No new posts or permission changes.
GUIDE_TARGETS = (
    (1577171866341085224, 1577886302962188289, 'public-command-guide-v2', 'commands'),
    (1577171856354574349, 1577891320637161647, 'arcade-guide-arcade-chat-v1', 'arcade'),
    (1577171857831108710, 1577891323875426399, 'arcade-guide-minigames-v1', 'arcade'),
    (1577171858883616780, 1577891328006823966, 'arcade-guide-virtual-economy-v1', 'arcade'),
    (1577171864479076404, 1577891331886289030, 'arcade-guide-leaderboards-v1', 'arcade'),
    (1577171867347976266, 1577891335552368812, 'arcade-guide-community-events-v1', 'events'),
)

PRIVACY = (
    "**What the Gyuki Labs bot stores**\n"
    "• Your Discord user ID with your XP and badges; legacy balances pending migration, equipment, accrual timestamps, workshop activity, suggestion votes and transaction journal\n"
    "• Tickets, bug reports and tester applications you submit (text you entered, sanitised)\n"
    "• Benchmark results you submit (hardware, settings, FPS)\n"
    "• Who thanked whom per day (to prevent abuse)\n\n"
    "**Not stored:** your messages (only checked in memory for spam/XP), IP addresses, e-mail, payment data.\n"
    "**Purpose:** community features of this server only. No selling or ads. Separate optional technical-report exports may be reviewed using AI-assisted diagnostics.\n"
    "**Delete:** `/forgetme` removes your profile and workshop data; shared vendor data and transaction reconciliation records require staff review; benchmark author links are removed. Tickets, moderation records, Discord messages, backups and Git history need a staff request.\n"
    "Questions: open a ticket. The optional GitHub reporting bridge has a separate consent and deletion process."
)


class Ops(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.backup_status = 'Not checked yet'
        self.vendor_status = 'Not checked yet'
        self.vendor_probe.start()
        self.backup_loop.start()
        self.heartbeat.start()
        self.sync_guides.start()

    def cog_unload(self):
        self.vendor_probe.cancel()
        self.backup_loop.cancel()
        self.heartbeat.cancel()
        self.sync_guides.cancel()

    @tasks.loop(minutes=30)
    async def vendor_probe(self):
        from ..logic.shared_coins import Vendor
        try:
            catalog = await Vendor(self.bot.guild_id).catalog()
            self.vendor_status = f"Read-only catalogue verified: {len(catalog)} items"
            log.info("GYUKI_SHARED_CATALOG_READY %d", len(catalog))
        except Exception as exc:
            self.vendor_status = "Not ready (" + type(exc).__name__ + ")"
            log.warning("GYUKI_SHARED_CATALOG_NOT_READY %s", type(exc).__name__)

    @vendor_probe.before_loop
    async def _wait_vendor(self):
        await self.bot.wait_until_ready()

    @tasks.loop(hours=24)
    async def backup_loop(self):
        try:
            self.backup_status = await asyncio.to_thread(snapshot, self.bot.db.path)
        except Exception as exc:
            self.backup_status = "FAILED (" + type(exc).__name__ + ")"
            log.warning("Local database backup failed (%s)", type(exc).__name__)
        self.backup_status += " · " + dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")

    @backup_loop.before_loop
    async def _wait_backup(self):
        await self.bot.wait_until_ready()

    @app_commands.command(description="Check if the Gyuki Labs bot responds")
    @app_commands.checks.cooldown(1, 10)
    async def ping(self, interaction: discord.Interaction):
        latency = self.bot.latency
        label = f"{latency*1000:.0f} ms" if math.isfinite(latency) else "not measured"
        await interaction.response.send_message(f"Gyuki Labs is responding. Gateway latency: {label}.", ephemeral=True)

    @tasks.loop(hours=6)
    async def sync_guides(self):
        names = {cmd.qualified_name for cmd in self.bot.tree.walk_commands()
                 if isinstance(cmd, app_commands.Command)}
        if not {"lab help", "lab shop", "ping"} <= names:
            return
        for cid, mid, key, kind in GUIDE_TARGETS:
            try:
                ch = self.bot.get_channel(cid)
                if not isinstance(ch, discord.TextChannel) or ch.guild.id != self.bot.guild_id:
                    continue
                m = await ch.fetch_message(mid)
                if m.author.id != self.bot.user.id or len(m.embeds) != 1:
                    continue
                old = m.embeds[0]
                if old.footer.text != "Gyuki Labs | " + key:
                    continue
                e = discord.Embed.from_dict(old.to_dict())
                if kind == "commands":
                    e.description = "Public Gyuki Labs commands. Select the correct app in the Discord picker. UnbelievaBoat provides the only spendable wallet. Use /ping to test responsiveness."
                    e.clear_fields()
                    for group, value in guide_fields(names):
                        e.add_field(name=group, value=value, inline=False)
                elif kind == "events":
                    e.clear_fields()
                    e.add_field(name="Event calendar", value="Use /events or the native Discord Events tab for visible upcoming events. Discord handles RSVPs and event notifications.", inline=False)
                else:
                    # Replace only the explicitly managed arcade guide text.
                    e.description = {
                        "arcade-guide-arcade-chat-v1": "Community Arcade: UnbelievaBoat provides the only spendable coins. Use /help for commands.",
                        "arcade-guide-minigames-v1": "Gyuki Labs: /trivia, /tictactoe, /connect4, /coinflip and /dice. Skill-game rewards are bounded. Coinflip and dice are for fun only.",
                        "arcade-guide-virtual-economy-v1": "Use UnbelievaBoat /item store, /item buy and its balance command. No separate Gyuki balance.",
                        "arcade-guide-leaderboards-v1": "Use UnbelievaBoat for coin rankings; Gyuki /leaderboard is XP, /lab leaderboard is lifetime workshop activity."
                    }.get(key, e.description)
                    e.clear_fields()
                    e.add_field(name="Lab Workshop", value=WORKSHOP, inline=False)
                if len(e) <= 6000 and e.to_dict() != old.to_dict():
                    await m.edit(embed=e, allowed_mentions=discord.AllowedMentions.none())
            except Exception as exc:
                log.warning("Managed guide sync failed (%s); retry next cycle", type(exc).__name__)

    @sync_guides.before_loop
    async def _wait_guides(self):
        await self.bot.wait_until_ready()

    @app_commands.command(description="What data the bot stores and how to delete it")
    async def privacy(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=embed("Privacy", PRIVACY, "light"), ephemeral=True)

    @app_commands.command(description="Delete your stored profile data (XP, points, badges)")
    async def forgetme(self, interaction: discord.Interaction, confirm: bool):
        if not confirm:
            await interaction.response.send_message("Run `/forgetme confirm:True` to delete your data. This can't be undone.", ephemeral=True)
            return
        try:
            await self.bot.db.delete_user_data(interaction.user.id)
        except ValueError:
            await interaction.response.send_message('A shared coin transaction needs reconciliation first. Contact staff privately.', ephemeral=True)
            return
        await interaction.response.send_message("Your profile data was deleted.", ephemeral=True)

    async def status_embed(self) -> discord.Embed:
        db = self.bot.db
        counts = {t: (await db.one(f"SELECT COUNT(*) AS n FROM {t}"))["n"] for t in ("users", "tickets", "bugreports", "benchmarks")}
        up = int(time.time() - self.bot.started)
        e = embed("Bot status", color="success")
        e.add_field(name="Latency", value=f"{self.bot.latency * 1000:.0f} ms" if math.isfinite(self.bot.latency) else "not measured")
        feeds = self.bot.get_cog("Feeds")
        if feeds:
            entries = [f"{k}: {v}" for k, v in feeds.health.items()]
            e.add_field(name="Feed checks", value="\n".join(entries)[:1024] or "Not checked yet", inline=False)
        community_ops = self.bot.get_cog("CommunityOps")
        if community_ops:
            e.add_field(name="Community automation", value="\n".join(f"{k}: {v}" for k,v in community_ops.health.items()) or "Not checked yet", inline=False)
        pending = await db.one("SELECT COUNT(*) AS n FROM coin_journal WHERE status='pending'")
        e.add_field(name="Shared economy", value=self.vendor_status, inline=False)
        e.add_field(name="Shared coin reconciliation", value=f"{pending['n']} pending payouts", inline=False)
        e.add_field(name="Local backup", value=self.backup_status, inline=False)
        e.add_field(name="Uptime", value=f"{up // 3600} h {up % 3600 // 60} min")
        e.add_field(name="Python / discord.py", value=f"{platform.python_version()} / {discord.__version__}")
        e.add_field(name="Records", value=" · ".join(f"{k}: {v}" for k, v in counts.items()), inline=False)
        return e

    @app_commands.command(description="Staff: bot health")
    @staff_only("staff")
    async def botstatus(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=await self.status_embed(), ephemeral=True)

    @tasks.loop(time=dt.time(hour=9, minute=13, tzinfo=dt.timezone.utc))  # once a day, not on every restart
    async def heartbeat(self):
        ch = self.bot.channel("bot_status")
        if isinstance(ch, discord.TextChannel):
            try:
                await ch.send(embed=await self.status_embed(), allowed_mentions=discord.AllowedMentions.none())
            except Exception as exc:
                log.warning("Heartbeat failed (%s); retry on next scheduled run", type(exc).__name__)

    @heartbeat.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Ops(bot))
