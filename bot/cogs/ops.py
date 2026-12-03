"""Privacy, health checks and status heartbeat."""
from __future__ import annotations

import datetime as dt
import platform
import time

import discord
from discord import app_commands
from discord.ext import commands, tasks

from ..app import embed, staff_only

PRIVACY = (
    "**What the Gyuki Labs bot stores**\n"
    "• Your Discord user ID with your XP, points, daily streak and unlocked badges; Lab Credits, equipment and daily workshop/puzzle counts\n"
    "• Tickets, bug reports and tester applications you submit (text you entered, sanitised)\n"
    "• Benchmark results you submit (hardware, settings, FPS)\n"
    "• Who thanked whom per day (to prevent abuse)\n\n"
    "**Not stored:** your messages (only checked in memory for spam/XP), IP addresses, e-mail, payment data.\n"
    "**Purpose:** community features of this server only. No selling or ads. Separate optional technical-report exports may be reviewed using AI-assisted diagnostics.\n"
    "**Delete:** `/forgetme` removes your profile and Lab Workshop data; benchmark author links are removed. Tickets, moderation records, Discord messages, backups and Git history need a staff request.\n"
    "Questions: open a ticket. The optional GitHub reporting bridge has a separate consent and deletion process."
)


class Ops(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.heartbeat.start()

    def cog_unload(self):
        self.heartbeat.cancel()

    @app_commands.command(description="What data the bot stores and how to delete it")
    async def privacy(self, interaction: discord.Interaction):
        await interaction.response.send_message(embed=embed("Privacy", PRIVACY, "light"), ephemeral=True)

    @app_commands.command(description="Delete your stored profile data (XP, points, badges)")
    async def forgetme(self, interaction: discord.Interaction, confirm: bool):
        if not confirm:
            await interaction.response.send_message("Run `/forgetme confirm:True` to delete your data. This can't be undone.", ephemeral=True)
            return
        await self.bot.db.delete_user_data(interaction.user.id)
        await interaction.response.send_message("Your profile data was deleted.", ephemeral=True)

    async def status_embed(self) -> discord.Embed:
        db = self.bot.db
        counts = {t: (await db.one(f"SELECT COUNT(*) AS n FROM {t}"))["n"] for t in ("users", "tickets", "bugreports", "benchmarks")}
        up = int(time.time() - self.bot.started)
        e = embed("Bot status", color="success")
        e.add_field(name="Latency", value=f"{self.bot.latency * 1000:.0f} ms")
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
            await ch.send(embed=await self.status_embed())

    @heartbeat.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()


async def setup(bot):
    await bot.add_cog(Ops(bot))
