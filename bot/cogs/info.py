"""Project information commands. Only confirmed facts from config/ and public GitHub data."""
from __future__ import annotations

import re
import time

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

from glinfra import embeds as E
from glinfra.config import load_content

from ..app import embed

GITHUB_API = "https://api.github.com/repos/{repo}/releases"
CACHE_SECONDS = 600


def _section(body: str, *names: str) -> str:
    """Return the markdown section whose heading contains one of `names`."""
    lines, grab, out = (body or "").splitlines(), False, []
    for line in lines:
        if re.match(r"^\s*#{1,6}\s", line):
            grab = any(n in line.lower() for n in names)
            continue
        if grab:
            out.append(line)
    return "\n".join(out).strip()


class Info(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self._releases: tuple[float, list[dict]] = (0.0, [])

    async def releases(self) -> list[dict]:
        ts, data = self._releases
        if time.time() - ts < CACHE_SECONDS:
            return data
        repo = self.bot.status_data["project"]["repo"]
        try:
            async with aiohttp.ClientSession(headers={"User-Agent": "gyuki-labs-bot",
                                                      "Accept": "application/vnd.github+json"}) as s:
                async with s.get(GITHUB_API.format(repo=repo), params={"per_page": 10}, timeout=aiohttp.ClientTimeout(total=10)) as r:
                    data = await r.json() if r.status == 200 else data
        except (aiohttp.ClientError, TimeoutError):
            pass  # keep the cached copy
        data = [d for d in data if not d.get("draft")]
        self._releases = (time.time(), data)
        return data

    def release_embed(self, rel: dict) -> discord.Embed:
        e = embed(f"VIctory {rel.get('name') or rel['tag_name']}", url=rel["html_url"], color="primary")
        e.add_field(name="Version", value=f"`{rel['tag_name']}`" + (" (pre-release)" if rel.get("prerelease") else ""), inline=True)
        e.add_field(name="Published", value=f"<t:{int(discord.utils.parse_time(rel['published_at']).timestamp())}:D>", inline=True)
        notes = _section(rel.get("body") or "", "improve", "change", "new", "highlight") or (rel.get("body") or "")
        if notes:
            e.add_field(name="Notes", value=E.truncate(notes, 1000), inline=False)
        assets = [a for a in rel.get("assets", []) if a["name"].endswith(".exe")]
        if assets:
            e.add_field(name="Downloads", value="\n".join(f"[{a['name']}]({a['browser_download_url']})" for a in assets[:5]), inline=False)
        e.add_field(name="Verify", value="Compare the SHA-256 on the release page with the first lines of victory.exe's output.", inline=False)
        return e

    # ------------------------------------------------------------------ commands
    @app_commands.command(description="All Gyuki Labs bot commands")
    async def help(self, interaction: discord.Interaction):
        e = embed("Gyuki Labs — commands", color="light")
        e.add_field(name="Project", value="`/latest` `/release` `/changelog` `/roadmap` `/status` `/github` `/buildwatch`", inline=False)
        e.add_field(name="Help", value="`/faq` `/knownissues` `/shaderhelp` `/support` `/ticket` `/bugreport`", inline=False)
        e.add_field(name="Testing", value="`/benchmark submit` `/benchmark list` `/compatibility` `/hardware` `/tester`", inline=False)
        e.add_field(name="Community", value="`/profile` `/rank` `/leaderboard` `/thanks` `/suggest` `/report`", inline=False)
        e.add_field(name="Arcade", value="`/daily` `/balance` `/shop` `/trivia` `/tictactoe` `/connect4` `/coinflip` `/dice`\nCasino (free points): `/blackjack` `/roulette` `/slots`", inline=False)
        e.add_field(name="Lab Workshop", value="**/lab help** · **/lab work** · **/lab puzzle** · **/lab shop** · **/lab buy** · **/lab inventory** · **/lab leaderboard** — separate non-wagering Lab Credits", inline=False)
        e.add_field(name="Privacy", value="`/privacy` — what is stored and how to delete it", inline=False)
        await interaction.response.send_message(embed=e, ephemeral=True)

    @app_commands.command(description="The newest VIctory release")
    @app_commands.checks.cooldown(2, 30)
    async def latest(self, interaction: discord.Interaction):
        await interaction.response.defer()
        rels = [r for r in await self.releases() if not r.get("prerelease")]
        if not rels:
            await interaction.followup.send(embed=embed("No release found", "There is no published release yet, or GitHub could not be reached.",
                                                        "warning"))
            return
        await interaction.followup.send(embed=self.release_embed(rels[0]))

    async def _tags(self, interaction: discord.Interaction, current: str):
        return [app_commands.Choice(name=r["tag_name"], value=r["tag_name"])
                for r in await self.releases() if current.lower() in r["tag_name"].lower()][:25]

    @app_commands.command(description="Details of a specific release")
    @app_commands.describe(version="Release tag")
    @app_commands.autocomplete(version=_tags)
    @app_commands.checks.cooldown(2, 30)
    async def release(self, interaction: discord.Interaction, version: str):
        await interaction.response.defer()
        rel = next((r for r in await self.releases() if r["tag_name"] == version), None)
        if not rel:
            await interaction.followup.send(f"No release `{discord.utils.escape_markdown(version)}` found.", ephemeral=True)
            return
        await interaction.followup.send(embed=self.release_embed(rel))

    @app_commands.command(description="What changed in recent releases")
    @app_commands.checks.cooldown(2, 30)
    async def changelog(self, interaction: discord.Interaction):
        await interaction.response.defer()
        rels = await self.releases()
        e = embed("Changelog", color="light")
        for r in rels[:5]:
            body = _section(r.get("body") or "", "change", "fix", "improve") or (r.get("body") or "—")
            e.add_field(name=r["tag_name"], value=E.truncate(body, 300), inline=False)
        if not rels:
            e.description = "No releases yet."
        e.add_field(name="Full history", value=self.bot.status_data["project"]["releases_url"], inline=False)
        await interaction.followup.send(embed=e)

    @app_commands.command(description="What we work on next (no dates promised)")
    async def roadmap(self, interaction: discord.Interaction):
        spec = load_content("roadmap.yaml")["embeds"][0]
        await interaction.response.send_message(embed=discord.Embed.from_dict(E.build_embed(spec, footer=None)))

    @app_commands.command(description="Road to 30 FPS — measured results only")
    async def status(self, interaction: discord.Interaction):
        spec = E.status_embeds(self.bot.status_data)["embeds"][0]
        await interaction.response.send_message(embed=discord.Embed.from_dict(E.build_embed(spec)))

    async def _faq_keys(self, interaction: discord.Interaction, current: str):
        entries = load_content("faq.yaml")["entries"]
        return [app_commands.Choice(name=E.truncate(e["q"], 100), value=e["key"]) for e in entries
                if current.lower() in (e["q"] + e["key"]).lower()][:25]

    @app_commands.command(description="Confirmed answers to common questions")
    @app_commands.autocomplete(question=_faq_keys)
    async def faq(self, interaction: discord.Interaction, question: str | None = None):
        entries = load_content("faq.yaml")["entries"]
        if question:
            e = next((x for x in entries if x["key"] == question), None)
            if not e:
                await interaction.response.send_message("Unknown question — pick one from the list.", ephemeral=True)
                return
            await interaction.response.send_message(embed=embed(e["q"], e["a"], "light"))
            return
        spec = E.faq_embeds(load_content("faq.yaml"))["embeds"][0]
        await interaction.response.send_message(embed=discord.Embed.from_dict(E.build_embed(spec)), ephemeral=True)

    @app_commands.command(description="Problems we already know about")
    async def knownissues(self, interaction: discord.Interaction):
        spec = E.known_issue_embeds(load_content("known_issues.yaml"))["embeds"][0]
        await interaction.response.send_message(embed=discord.Embed.from_dict(E.build_embed(spec)))

    @app_commands.command(description="Links to the project on GitHub")
    async def github(self, interaction: discord.Interaction):
        p = self.bot.status_data["project"]
        e = embed("VIctory-RTX3050-4gb on GitHub", color="light")
        e.add_field(name="Repository", value=p["repo_url"], inline=False)
        e.add_field(name="Releases (only official download)", value=p["releases_url"], inline=False)
        e.add_field(name="Issues", value=p["issues_url"], inline=False)
        e.add_field(name="Upstream VIctory (credit)", value=p["upstream_url"], inline=False)
        e.add_field(name="License", value=p["license"], inline=True)
        await interaction.response.send_message(embed=e)

    @app_commands.command(description="Shader pre-caching and pipeline warm-up")
    async def shaderhelp(self, interaction: discord.Interaction):
        e = embed("Shaders: translate them once before playing", color="light", description=(
            "On the first start tens of thousands of shaders are translated while the game runs: "
            "a black/frozen window and 1-2 fps for many minutes are normal then.\n\n"
            "**Do this once (per victory.exe update):**\n"
            "```powershell\n$env:VICTORY_HOST_WAVE = \"32\"   # NVIDIA cards\nvictory.exe shaders \"C:\\Games\\<game folder>\"\n```"
            "Give it the **folder**, not the .exe. Launchers: run their warm-up (`warm` / `preload`)."))
        e.add_field(name="Still slow?", value="Post in #shader-and-pipeline-help with your GPU, driver and the first lines of victory.exe's output.")
        await interaction.response.send_message(embed=e)

    @app_commands.command(description="Where to get help")
    async def support(self, interaction: discord.Interaction):
        e = embed("Getting help", color="success", description=(
            "1. Check `/faq`, `/knownissues` and #troubleshooting.\n"
            "2. Public help: post in #technical-support (one problem per post).\n"
            "3. Bug? Use `/bugreport` for the structured form.\n"
            "4. Private problem? `/ticket` opens a private thread with the support team.\n\n"
            "Answers from other members are community help, not guaranteed fixes. Confirmed fixes are marked ✅."))
        await interaction.response.send_message(embed=e, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Info(bot))
