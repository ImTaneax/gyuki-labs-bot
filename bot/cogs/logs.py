"""/submit-log: structured analysis of a victory.exe log. Raw logs are never stored or reposted."""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from ..app import embed
from ..logic.loganalysis import MAX_BYTES, analyse, decode

ALLOWED = (".txt", ".log")


def report_embed(rep, filename: str, *, shared: bool = False) -> discord.Embed:
    o = rep.observations
    e = embed("🧾 Log analysis (automated)", color="light", description=(
        "Automated summary of the log you submitted. It reads known markers only and does not replace a human check."))
    facts = []
    for label, key in (("Build", "build"), ("GPU", "gpu"), ("Profile", "console_profile"), ("Defaults applied", "defaults_applied"),
                       ("Shader index", "shader_index"), ("Frame generation", "frame_generation"),
                       ("Commit memory left", "commit_left_gb")):
        if key in o:
            if shared and key not in {"defaults_applied", "commit_left_gb"}:
                continue
            from glinfra.sanitize import sanitize
            val = f"{o[key]} GB" if key == "commit_left_gb" else o[key]
            facts.append(f"**{label}:** {discord.utils.escape_mentions(sanitize(str(val)))[:150]}")
    if "vram_mib" in o:
        facts.append(f"**VRAM:** {o['vram_mib']} MiB")
    if "sha256" in o:
        facts.append(f"**SHA-256:** `{o['sha256'][:16]}…` — compare with the release page")
    e.add_field(name="Observations", value="\n".join(facts)[:1024] or "Nothing recognised.", inline=False)
    e.add_field(name="Detected problems", value="\n".join(f"• {p}" for p in rep.problems)[:1024] or "None of the known error markers.",
                inline=False)
    if rep.causes:
        e.add_field(name="Documented fixes (from the FAQ)", value="\n".join(f"• {t} (`/faq {k}`)" for k, t in rep.causes)[:1024],
                    inline=False)
    if rep.top_errors:
        e.add_field(name="Most frequent errors", value="\n".join(f"`{n}×` {m[:90]}" for m, n in rep.top_errors)[:1024], inline=False)
    if rep.top_warnings:
        e.add_field(name="Most frequent warnings", value="\n".join(f"`{n}×` {m[:90]}" for m, n in rep.top_warnings)[:1024], inline=False)
    if rep.privacy:
        e.add_field(name="⚠️ Privacy", value=f"Your log contains {', '.join(rep.privacy)}. Remove it before posting the file anywhere "
                                            "public. It was not stored or shown here.", inline=False)
    verdict = ("No documented fix matches — please open a `/ticket open` so a human can look at it." if rep.needs_human
               else "If this did not solve it, open a `/ticket open` and mention this summary.")
    e.add_field(name="Next step", value=verdict, inline=False)
    e.set_footer(text=f"{filename} · {rep.lines:,} lines{' (truncated)' if rep.truncated else ''} · raw log discarded after analysis")
    return e


class Logs(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(name="submit-log", description="Upload victory.exe's output (.txt/.log) for an automated analysis")
    @app_commands.describe(file="victory.exe output saved as .txt or .log (max 8 MB)",
                           share="Post the summary visibly (in a ticket/bug thread) instead of only to you")
    @app_commands.checks.cooldown(3, 600)
    async def submit_log(self, interaction: discord.Interaction, file: discord.Attachment, share: bool = False):
        name = file.filename.lower()
        if not name.endswith(ALLOWED):
            await interaction.response.send_message("Please upload a `.txt` or `.log` file.", ephemeral=True)
            return
        if file.size > MAX_BYTES:
            await interaction.response.send_message("The file is larger than 8 MB. Send only the start of the log and the part around the problem.",
                                                    ephemeral=True)
            return
        if share:
            ch=interaction.channel
            if not isinstance(ch, discord.Thread) or not any(parent and ch.parent_id==parent.id for parent in (self.bot.channel("tickets"),self.bot.channel("bug_reports"))):
                await interaction.response.send_message("Visible log summaries are only available inside support or bug-report threads. Run without share for a private result.", ephemeral=True)
                return
        await interaction.response.defer(ephemeral=not share, thinking=True)
        data = await file.read()               # held in memory only, never written to disk
        if len(data)>MAX_BYTES:
            await interaction.followup.send("File exceeds the analysis limit.",ephemeral=True)
            return
        import asyncio
        rep = await asyncio.to_thread(lambda: analyse(decode(data)))
        del data
        await interaction.followup.send(embed=report_embed(rep, "submitted log", shared=share),
                                        ephemeral=not share)


async def setup(bot):
    await bot.add_cog(Logs(bot))
