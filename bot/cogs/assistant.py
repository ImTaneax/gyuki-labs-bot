"""Gyuki Labs Support Assistant (automated). Answers only from verified project data."""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from glinfra.config import load_content
from glinfra.sanitize import sanitize

from ..app import embed
from ..logic.knowledge import STATUS, best_faq, gpu_status


class Assistant(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    async def answer(self, question: str) -> discord.Embed:
        faq = load_content("faq.yaml")["entries"]
        known = load_content("known_issues.yaml")["entries"]
        rows = await self.bot.db.all("SELECT gpu, avg_fps, verification FROM benchmarks WHERE verification!='not_comparable' ORDER BY id DESC LIMIT 2000")
        e = embed("🤖 Gyuki Labs Support Assistant", f"> {discord.utils.escape_mentions(question[:300])}", "light")
        found = False
        hw = gpu_status(question, rows)
        if hw:
            found = True
            e.add_field(name=STATUS[hw[0]], value=hw[1], inline=False)
        for hit in best_faq(question, faq, known):
            found = True
            if hit["type"] == "faq":
                e.add_field(name=f"📘 {hit['q']}", value=hit["a"][:1024], inline=False)
            else:
                e.add_field(name=f"{STATUS['known']}: {hit['title']} — {hit['status']}", value=hit["details"][:1024], inline=False)
        if not found:
            e.add_field(name="No verified answer", value=(
                "I don't have a confirmed answer for this, and I won't guess. Please open a `/ticket open` or post in "
                "#technical-support — a human will help. Tip: `/submit-log` analyses victory.exe's output."), inline=False)
        e.set_footer(text="Automated answer from the FAQ, known issues and benchmark data · not a human · not a guarantee")
        return e

    @app_commands.command(description="Ask the automated support assistant (answers only from verified project info)")
    @app_commands.checks.cooldown(4, 60)
    async def ask(self, interaction: discord.Interaction, question: app_commands.Range[str, 5, 300]):
        await interaction.response.defer(ephemeral=True)
        safe = sanitize(question, extra_names=(interaction.user.name, interaction.user.display_name))
        await interaction.followup.send(embed=await self.answer(safe), ephemeral=True)


async def setup(bot):
    await bot.add_cog(Assistant(bot))
