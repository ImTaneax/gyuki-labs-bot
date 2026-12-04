"""Gyuki Labs bot: client setup, shared helpers, error handling."""
from __future__ import annotations

import logging
import os
import time
from collections import defaultdict, deque
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from glinfra import brand
from glinfra.config import CONFIG_DIR, base_name, load_bot_config, load_status

from .db import DB

log = logging.getLogger("gyuki.bot")
ROOT = Path(__file__).resolve().parent.parent
COGS = ["moderation", "security", "info", "support", "tickets", "benchmarks", "community", "arcade", "roles", "feeds", "logs", "assistant", "ops", "lab", "community_ops", "ticket_intake", "verification"]


def embed(title: str | None = None, description: str | None = None, color: str = "primary", **kw) -> discord.Embed:
    e = discord.Embed(title=title, description=description, color=brand.color(color), **kw)
    e.set_footer(text=brand.FOOTER)
    return e


class RateLimiter:
    """Per-user sliding-window limiter for expensive actions (reports, tickets...)."""

    def __init__(self):
        self._hits: dict[tuple[str, int], deque] = defaultdict(deque)

    def hit(self, key: str, user_id: int, limit: int, window: int = 3600) -> bool:
        q, now = self._hits[(key, user_id)], time.monotonic()
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


class GyukiBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True   # privileged: XP anti-spam checks message length/duplicates
        intents.members = True           # privileged: assign level / self roles reliably
        super().__init__(command_prefix=commands.when_mentioned, intents=intents,
                         allowed_mentions=discord.AllowedMentions.none(),
                         activity=discord.Activity(type=discord.ActivityType.watching, name="/help · Road to 30 FPS"))
        self.cfg = load_bot_config()
        self.status_data = load_status()
        self.db = DB(Path(os.environ.get("GYUKI_DB", ROOT / "data" / "gyuki.sqlite3")))
        self.limits = RateLimiter()
        self.guild_id = int(os.environ["DISCORD_GUILD_ID"])
        self.started = time.time()

    # ------------------------------------------------------------ helpers
    @property
    def guild(self) -> discord.Guild | None:
        return self.get_guild(self.guild_id)

    def channel(self, key_or_name: str) -> discord.abc.GuildChannel | None:
        name = self.cfg["channels"].get(key_or_name, key_or_name)
        if not self.guild:
            return None
        return next((c for c in self.guild.channels if base_name(c.name) == name), None)

    def role(self, name: str) -> discord.Role | None:
        return discord.utils.get(self.guild.roles, name=name) if self.guild else None

    def has_any(self, member: discord.abc.User, group: str) -> bool:
        if not isinstance(member, discord.Member):
            return False
        if member.guild_permissions.administrator or member.id == member.guild.owner_id:
            return True
        names = set(self.cfg["roles"][group])
        return any(r.name in names for r in member.roles)

    # ------------------------------------------------------------ lifecycle
    async def setup_hook(self) -> None:
        if os.getenv("GYUKI_REQUIRE_EXISTING_DB") == "1":
            # Refuse to create an empty profile database during production cutover.
            if not self.db.path.is_file():
                raise RuntimeError("Existing Gyuki database not found; cutover stopped")
            from .logic.backup import snapshot
            import asyncio
            await asyncio.to_thread(snapshot, self.db.path)
            log.info("GYUKI_PRE_CUTOVER_BACKUP verified")
        await self.db.open()
        for cog in COGS:
            await self.load_extension(f"bot.cogs.{cog}")
        guild = discord.Object(id=self.guild_id)
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)   # guild sync: instant, no global propagation delay
        log.info("synced %d commands to guild %s", len(synced), self.guild_id)
        self.tree.on_error = self.on_app_command_error

    async def close(self) -> None:
        await self.db.close()
        await super().close()

    async def on_ready(self) -> None:
        log.info("ready as %s in %d guild(s)", self.user, len(self.guilds))
        for g in self.guilds:
            if g.id != self.guild_id:
                log.warning("bot is in an unexpected guild %s (%s); leaving", g.name, g.id)
                await g.leave()

    async def on_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            msg = f"Slow down — try again in {error.retry_after:.0f}s."
        elif isinstance(error, (app_commands.CheckFailure, app_commands.MissingPermissions)):
            msg = "You can't use this command here."
        else:
            log.exception("command %s failed", interaction.command and interaction.command.name, exc_info=error)
            msg = "Something went wrong. The team has been notified."
            ch = self.channel("bot_status")
            if isinstance(ch, discord.TextChannel):
                try:
                    await ch.send(embed=embed("Command error", f"`/{interaction.command and interaction.command.qualified_name}`: "
                                              f"`{type(error.original if hasattr(error, 'original') else error).__name__}`",
                                              "danger"))
                except discord.HTTPException:
                    pass
        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except discord.HTTPException:
            pass


def staff_only(group: str = "staff"):
    async def predicate(interaction: discord.Interaction) -> bool:
        return interaction.client.has_any(interaction.user, group)
    return app_commands.check(predicate)
