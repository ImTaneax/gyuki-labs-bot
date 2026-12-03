"""Levels/XP, thanks, staff awards, profile, leaderboard, starboard."""
from __future__ import annotations

import asyncio
import datetime as dt
import logging

import discord
from discord import app_commands
from discord.ext import commands, tasks

from glinfra.config import base_name

from ..app import embed, staff_only
from ..logic.xp import AntiFarm, level_from_xp, reward_roles_for, roll_xp


log = logging.getLogger(__name__)

PUBLIC_STARBOARD_SOURCES = frozenset({"general", "off-topic", "media"})

def starboard_source_allowed(channel, board, guild) -> bool:
    """Never copy from private, role-gated, ticket, forum or thread channels."""
    return (
        isinstance(channel, discord.TextChannel)
        and isinstance(board, discord.TextChannel)
        and channel.id != board.id
        and base_name(channel.name) in PUBLIC_STARBOARD_SOURCES
        and not channel.is_nsfw()
        and not board.is_nsfw()
        and channel.permissions_for(guild.default_role).view_channel
        and board.permissions_for(guild.default_role).view_channel
    )


def bar(cur: int, need: int, width: int = 14) -> str:
    filled = int(width * cur / max(need, 1))
    return "█" * filled + "░" * (width - filled)


class Community(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        x = bot.cfg["xp"]
        self.farm = AntiFarm(cooldown=x["cooldown_seconds"], min_length=x["min_length"], duplicate_window=x["duplicate_window"])
        self._starboard_lock = asyncio.Lock()
        self.weekly_leaderboard.start()

    def cog_unload(self):
        self.weekly_leaderboard.cancel()

    async def grant_xp(self, member: discord.abc.User, amount: int, reason: str = "") -> None:
        x = self.bot.cfg["xp"]
        if amount <= 0:
            return
        total = await self.bot.db.grant_xp(
            member.id, amount, dt.datetime.now(dt.timezone.utc).date().isoformat(),
            x["daily_cap"] if reason == "message" else None,
        )
        level, _, _ = level_from_xp(total)
        if isinstance(member, discord.Member):
            await self.sync_level_roles(member, level)

    async def sync_level_roles(self, member: discord.Member, level: int) -> None:
        wanted = reward_roles_for(level, {int(k): v for k, v in self.bot.cfg["xp"]["level_roles"].items()})
        roles = [r for r in (self.bot.role(n) for n in wanted) if r and r not in member.roles and not r.permissions.value]
        if roles:
            try:
                await member.add_roles(*roles, reason=f"Reached level {level}")
            except discord.HTTPException:
                pass

    # ---------------------------------------------------------------- XP from messages
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot or not message.guild or message.guild.id != self.bot.guild_id or message.webhook_id:
            return
        channel = message.channel.parent if isinstance(message.channel, discord.Thread) else message.channel
        name = base_name(getattr(channel, "name", ""))
        if name in self.bot.cfg["channels"]["no_xp"]:
            return
        if self.farm.check(message.author.id, message.content) is not None:
            return
        x = self.bot.cfg["xp"]
        mult = x["channel_multipliers"].get(name, 1.0)
        await self.grant_xp(message.author, roll_xp(*x["per_message"], multiplier=mult), reason="message")

    # ---------------------------------------------------------------- commands
    @app_commands.command(description="View upcoming official server events")
    @app_commands.checks.cooldown(1, 15)
    async def events(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        if interaction.guild_id != self.bot.guild_id:
            await interaction.followup.send("Use this in Gyuki Labs.", ephemeral=True)
            return
        try:
            events = await interaction.guild.fetch_scheduled_events()
        except discord.HTTPException:
            await interaction.followup.send("Events are temporarily unavailable. Check the server Events tab.", ephemeral=True)
            return
        visible = []
        for event in events:
            if event.status != discord.EventStatus.scheduled:
                continue
            if event.channel_id:
                channel = interaction.guild.get_channel(event.channel_id)
                if channel is None or not channel.permissions_for(interaction.user).view_channel:
                    continue
            # External event details are intentionally left to Discord's native Events tab.
            visible.append(event)
        lines = [f"**{discord.utils.escape_markdown(e.name[:100])}** — <t:{int(e.start_time.timestamp())}:F>" for e in sorted(visible, key=lambda e:e.start_time)[:10]]
        await interaction.followup.send(embed=embed("Upcoming events", "\n".join(lines) or "No visible upcoming events. Check the native Events tab.", "light"), ephemeral=True)

    @app_commands.command(description="Your level, points and badges")
    async def profile(self, interaction: discord.Interaction, member: discord.Member | None = None):
        m = member or interaction.user
        u = await self.bot.db.user(m.id)
        lvl, cur, need = level_from_xp(u["xp"])
        benches = await self.bot.db.one("SELECT COUNT(*) AS n FROM benchmarks WHERE user_id=?", m.id)
        bugs = await self.bot.db.one("SELECT COUNT(*) AS n FROM bugreports WHERE user_id=?", m.id)
        e = embed(f"{m.display_name}", color="primary")
        e.set_thumbnail(url=m.display_avatar.url)
        e.add_field(name=f"Level {lvl}", value=f"`{bar(cur, need)}` {cur}/{need} XP", inline=False)
        e.add_field(name=self.bot.cfg["economy"]["currency"], value=f"{u['points']:,}", inline=True)
        e.add_field(name="Benchmarks", value=str(benches["n"]), inline=True)
        e.add_field(name="Bug reports", value=str(bugs["n"]), inline=True)
        recog = [r.name for r in getattr(m, "roles", []) if r.name in ("Contributor", "Trusted Tester", "Beta Tester", "Early Supporter")]
        badges = recog + [b.replace("-", " ").title() for b in u["badges"]]
        e.add_field(name="Badges", value=", ".join(badges) or "—", inline=False)
        await interaction.response.send_message(embed=e)

    @app_commands.command(description="Your rank card")
    async def rank(self, interaction: discord.Interaction, member: discord.Member | None = None):
        m = member or interaction.user
        u = await self.bot.db.user(m.id)
        lvl, cur, need = level_from_xp(u["xp"])
        pos = await self.bot.db.one("SELECT COUNT(*)+1 AS p FROM users WHERE xp > ?", u["xp"])
        e = embed(f"#{pos['p']} · {m.display_name}", f"**Level {lvl}**\n`{bar(cur, need, 20)}`\n{cur} / {need} XP", "primary")
        e.set_thumbnail(url=m.display_avatar.url)
        await interaction.response.send_message(embed=e)

    @app_commands.command(description="Top members by level or points")
    @app_commands.choices(board=[app_commands.Choice(name="Level (XP)", value="xp"), app_commands.Choice(name="Points", value="points")])
    async def leaderboard(self, interaction: discord.Interaction, board: app_commands.Choice[str] | None = None):
        col = board.value if board else "xp"
        await interaction.response.send_message(embed=await self.leaderboard_embed(col))

    async def leaderboard_embed(self, col: str) -> discord.Embed:
        rows = await self.bot.db.leaderboard(col, 10)
        medals = ["🥇", "🥈", "🥉"] + ["▫️"] * 7
        lines = []
        for i, r in enumerate(rows):
            val = f"Level {level_from_xp(r['xp'])[0]} · {r['xp']:,} XP" if col == "xp" else f"{r['points']:,} pts"
            lines.append(f"{medals[i]} <@{r['user_id']}> — {val}")
        return embed("Leaderboard — " + ("Level" if col == "xp" else "Points"), "\n".join(lines) or "Nobody yet.", "primary")

    @app_commands.command(description="Thank someone who helped you (bonus XP, once per person per day)")
    async def thanks(self, interaction: discord.Interaction, member: discord.Member, reason: str | None = None):
        if member.bot or member.id == interaction.user.id:
            await interaction.response.send_message("Pick another member.", ephemeral=True)
            return
        day = dt.date.today().isoformat()
        inserted = await self.bot.db.record_thanks(interaction.user.id, member.id, day)
        if not inserted:
            await interaction.response.send_message("You already thanked them today. 💙", ephemeral=True)
            return
        await self.grant_xp(member, self.bot.cfg["xp"]["thanks_bonus"], reason="thanks")
        text = f"{interaction.user.mention} thanked {member.mention}" + (f": {discord.utils.escape_mentions(reason[:200])}" if reason else "")
        await interaction.response.send_message(embed=embed(None, f"🙏 {text}", "success"),
                                                allowed_mentions=discord.AllowedMentions(users=[member]))

    @app_commands.command(description="Staff: award bonus XP for an excellent bug report, benchmark or help")
    @staff_only("staff")
    async def award(self, interaction: discord.Interaction, member: discord.Member, reason: str):
        await self.grant_xp(member, self.bot.cfg["xp"]["award_bonus"], reason="award")
        await interaction.response.send_message(embed=embed("🏅 Award", f"{member.mention} — {discord.utils.escape_mentions(reason[:300])}", "primary"),
                                                allowed_mentions=discord.AllowedMentions(users=[member]))

    # ---------------------------------------------------------------- starboard
    @commands.Cog.listener()
    async def on_raw_reaction_add(self, payload: discord.RawReactionActionEvent):
        sb = self.bot.cfg["starboard"]
        if payload.guild_id != self.bot.guild_id or str(payload.emoji) != sb["emoji"]:
            return
        channel = self.bot.get_channel(payload.channel_id)
        board = self.bot.channel("hall_of_fame")
        guild = self.bot.guild
        if not guild or not starboard_source_allowed(channel, board, guild):
            return
        if base_name(channel.name) in sb["ignore_channels"]:
            return
        async with self._starboard_lock:
            if await self.bot.db.one("SELECT 1 AS x FROM starboard WHERE message_id=?", payload.message_id):
                return
            try:
                msg = await channel.fetch_message(payload.message_id)
            except discord.HTTPException:
                return
            react = discord.utils.get(msg.reactions, emoji=sb["emoji"])
            if not react or msg.author.bot or msg.webhook_id:
                return
            count = sum([1 async for u in react.users() if u.id != msg.author.id and not u.bot])
            if count < sb["threshold"]:
                return
            # Recheck access after network awaits. Link-only avoids duplicating content or attachments.
            if not starboard_source_allowed(channel, board, guild):
                return
            e = embed("Community highlight", "A community-selected public message.", "primary", timestamp=msg.created_at)
            e.add_field(name="Source", value=f"[Jump to message]({msg.jump_url}) in {channel.mention}")
            posted = await board.send(content=f"⭐ **{count}**", embed=e, allowed_mentions=discord.AllowedMentions.none())
            await self.bot.db.run("INSERT OR IGNORE INTO starboard VALUES (?,?)", msg.id, posted.id)

    # ---------------------------------------------------------------- weekly leaderboard
    @tasks.loop(time=dt.time(hour=18, minute=7, tzinfo=dt.timezone.utc))
    async def weekly_leaderboard(self):
        if dt.datetime.now(dt.timezone.utc).weekday() != 6:  # Sundays
            return
        ch = self.bot.channel("leaderboards")
        if isinstance(ch, discord.TextChannel):
            try:
                from ..logic.lab import LabStore
                rows = await LabStore(self.bot.db.path).leaderboard()
                lab = embed("Workshop leaderboard", "\n".join(f"{i}. <@{uid}> — {earned:,} LC" for i, (uid, earned) in enumerate(rows, 1)) or "No entries yet.")
                await ch.send(embeds=[await self.leaderboard_embed("xp"), await self.leaderboard_embed("points"), lab], allowed_mentions=discord.AllowedMentions.none())
            except Exception as exc:
                log.warning("Weekly leaderboard failed (%s); next scheduled run remains active", type(exc).__name__)

    @weekly_leaderboard.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Community(bot))
