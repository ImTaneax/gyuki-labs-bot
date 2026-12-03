"""Community benchmark and compatibility database."""
from __future__ import annotations

import discord
from discord import app_commands
from discord.ext import commands

from ..app import embed, staff_only
from ..db import now
from ..logic.benchmarks import VERIFICATION, BenchmarkError, parse_hardware, parse_result, summarize

UPSCALERS = ["DLSS Quality", "DLSS Balanced", "DLSS Performance", "FSR", "Game upscaler", "Own upscaler", "Native (none)"]
STABILITY = ["Stable", "Occasional stutter", "Frequent stutter", "Crashes"]


def fmt_row(r: dict) -> str:
    low = f" · 1% low **{r['low1_fps']:g}**" if r.get("low1_fps") is not None else ""
    return (f"`#{r['id']}` **{r['avg_fps']:g} fps**{low} — {r['gpu']} ({r['vram_gb']:g} GB) · {r['cpu']} · {r['ram_gb']:g} GB RAM\n"
            f"   {r['release']} · {r['resolution']} · {r['upscaler']}{' · FG' if r['framegen'] else ''} · "
            f"{r['stability']} · {VERIFICATION.get(r['verification'], r['verification'])}")


class Benchmarks(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    bench = app_commands.Group(name="benchmark", description="Community benchmark database")

    async def _distinct(self, column: str, current: str):
        rows = await self.bot.db.all(f"SELECT DISTINCT {column} AS v FROM benchmarks WHERE {column} LIKE ? LIMIT 25", f"%{current}%")
        return [app_commands.Choice(name=str(r["v"])[:100], value=str(r["v"])[:100]) for r in rows if r["v"]]

    async def ac_gpu(self, interaction, current):
        return await self._distinct("gpu", current)

    async def ac_cpu(self, interaction, current):
        return await self._distinct("cpu", current)

    async def ac_release(self, interaction, current):
        info = self.bot.get_cog("Info")
        tags = [r["tag_name"] for r in await info.releases()] if info else []
        return [app_commands.Choice(name=t, value=t) for t in tags if current.lower() in t.lower()][:25]

    @bench.command(name="submit", description="Add your benchmark result (self-reported until verified)")
    @app_commands.describe(gpu="e.g. RTX 3050 Laptop", vram="GPU memory in GB", cpu="e.g. i5-12450H", ram="System RAM in GB",
                           release="Release tag you tested", avg_fps="Average FPS (no frame generation counted if possible)",
                           low1_fps="1% low FPS (optional)", resolution="Output, or internal->output, e.g. 1113x626->1920x1080",
                           scenario="Where/what: e.g. walking downtown at night", settings="Graphics settings / profile",
                           issues="Visible graphics problems (optional)")
    @app_commands.choices(upscaler=[app_commands.Choice(name=u, value=u) for u in UPSCALERS],
                          stability=[app_commands.Choice(name=s, value=s) for s in STABILITY])
    @app_commands.autocomplete(release=ac_release)
    async def submit(self, interaction: discord.Interaction, gpu: str, vram: float, cpu: str, ram: float, release: str,
                     avg_fps: float, resolution: str, upscaler: app_commands.Choice[str], framegen: bool,
                     stability: app_commands.Choice[str], scenario: str, low1_fps: float | None = None,
                     settings: str = "", issues: str = ""):
        if not self.bot.limits.hit("bench", interaction.user.id, self.bot.cfg["limits"]["benchmark_per_hour"]):
            await interaction.response.send_message("Benchmark limit reached for this hour.", ephemeral=True)
            return
        try:
            hw = parse_hardware(gpu, str(vram), cpu, str(ram), release)
            res = parse_result(str(avg_fps), "" if low1_fps is None else str(low1_fps), resolution, settings, scenario)
        except BenchmarkError as exc:
            await interaction.response.send_message(f"❌ {exc}", ephemeral=True)
            return
        row = {**hw, **res, "framegen": int(framegen), "upscaler": upscaler.value, "stability": stability.value,
               "issues": issues[:300], "user_id": interaction.user.id, "created_at": now()}
        cols = ", ".join(row)
        bid = await self.bot.db.run(f"INSERT INTO benchmarks({cols}) VALUES ({', '.join('?' * len(row))})", *row.values())
        row.update(id=bid, verification="self_reported")
        e = embed(f"📈 Benchmark #{bid}", fmt_row(row), "light")
        e.add_field(name="Scenario", value=res["scenario"], inline=False)
        if res["settings"]:
            e.add_field(name="Settings", value=res["settings"], inline=False)
        if issues:
            e.add_field(name="Graphics issues", value=issues[:300], inline=False)
        if framegen:
            e.add_field(name="Note", value="Frame generation was on — not directly comparable with native frame rates.", inline=False)
        e.set_author(name=interaction.user.display_name)
        await interaction.response.send_message(embed=e)
        com = self.bot.get_cog("Community")
        if com:
            await com.grant_xp(interaction.user, 30, reason="benchmark")

    @bench.command(name="list", description="Search benchmark results")
    @app_commands.autocomplete(gpu=ac_gpu, cpu=ac_cpu, release=ac_release)
    async def list_(self, interaction: discord.Interaction, gpu: str | None = None, cpu: str | None = None,
                    min_ram: float | None = None, release: str | None = None, verified_only: bool = False):
        q, args = "SELECT * FROM benchmarks WHERE 1=1", []
        for col, val in (("gpu", gpu), ("cpu", cpu)):
            if val:
                q += f" AND {col} LIKE ?"
                args.append(f"%{val}%")
        if min_ram:
            q += " AND ram_gb >= ?"
            args.append(min_ram)
        if release:
            q += " AND release = ?"
            args.append(release)
        if verified_only:
            q += " AND verification IN ('reproduced','dev_verified')"
        rows = await self.bot.db.all(q + " ORDER BY created_at DESC LIMIT 10", *args)
        e = embed("Benchmark results", "\n".join(fmt_row(r) for r in rows) or "No results match.", "light")
        e.add_field(name="Labels", value=" · ".join(VERIFICATION.values()), inline=False)
        await interaction.response.send_message(embed=e)

    @bench.command(name="compare", description="Compare verified runs under identical non-FG test conditions")
    @app_commands.choices(upscaler=[app_commands.Choice(name=u, value=u) for u in UPSCALERS])
    @app_commands.checks.cooldown(1, 10)
    async def compare(self, interaction: discord.Interaction, release: str, resolution: str, upscaler: app_commands.Choice[str], scenario: str, settings: str):
        await interaction.response.defer(ephemeral=True)
        rows = await self.bot.db.all("SELECT * FROM benchmarks WHERE release=? AND resolution=? AND upscaler=? AND lower(trim(scenario))=lower(trim(?)) AND lower(trim(settings))=lower(trim(?)) AND framegen=0 AND verification IN ('reproduced','dev_verified') ORDER BY id DESC LIMIT 500", release.strip(), resolution.strip().lower().replace(" ", ""), upscaler.value, scenario[:200], settings[:200])
        from statistics import median
        groups = {}
        for r in rows:
            key = (r["gpu"], r["vram_gb"], r["cpu"], r["ram_gb"])
            groups.setdefault(key, []).append(r["avg_fps"])
        lines = [f"**{gpu} ({vram:g} GB)** · {cpu} · {ram:g} GB RAM — median {median(vals):.1f} FPS ({len(vals)} runs)" for (gpu,vram,cpu,ram),vals in sorted(groups.items(), key=lambda item: (-median(item[1]), item[0][0]))[:10]]
        e = embed("Matched benchmark comparison", "\n".join(lines) or "No verified runs match these conditions. Use /benchmark list to explore available results.", "light")
        e.set_footer(text="Same release, resolution, upscaler, scenario and settings; FG off. Verification labels do not guarantee identical drivers or thermals.")
        await interaction.followup.send(embed=e, ephemeral=True)

    @bench.command(name="verify", description="Developers: set the verification level of a result")
    @app_commands.choices(level=[app_commands.Choice(name=v, value=k) for k, v in VERIFICATION.items()])
    @staff_only("developers")
    async def verify(self, interaction: discord.Interaction, result_id: int, level: app_commands.Choice[str]):
        row = await self.bot.db.one("SELECT id FROM benchmarks WHERE id=?", result_id)
        if not row:
            await interaction.response.send_message("No such result.", ephemeral=True)
            return
        await self.bot.db.run("UPDATE benchmarks SET verification=? WHERE id=?", level.value, result_id)
        await interaction.response.send_message(f"Result #{result_id} is now **{level.name}**.")

    @app_commands.command(description="Compatibility overview from the benchmark database")
    @app_commands.autocomplete(gpu=ac_gpu, release=ac_release)
    async def compatibility(self, interaction: discord.Interaction, gpu: str | None = None, release: str | None = None):
        q, args = "SELECT * FROM benchmarks WHERE 1=1", []
        if gpu:
            q += " AND gpu LIKE ?"
            args.append(f"%{gpu}%")
        if release:
            q += " AND release = ?"
            args.append(release)
        rows = await self.bot.db.all(q + " ORDER BY id DESC LIMIT 2000", *args)
        groups = {}
        for r in rows:
            if r["verification"] == "not_comparable":
                continue
            counts = groups.setdefault(r["gpu"], [0, 0])
            counts[0 if r["verification"] in ("reproduced", "dev_verified") else 1] += 1
        summary = dict(sorted(groups.items(), key=lambda x: (-x[1][0], -sum(x[1]), x[0])))
        if not summary:
            await interaction.response.send_message(embed=embed("Compatibility", "No results yet. Be the first: `/benchmark submit`.", "warning"))
            return
        lines = [f"**{discord.utils.escape_markdown(str(g))}** — {v[0]} verified · {v[1]} self-reported" for g,v in list(summary.items())[:15]]
        e = embed("Compatibility overview", "\n".join(lines), "light")
        e.add_field(name="Read this", value="Evidence counts from up to 2,000 recent matching runs. Not a playability guarantee. Use /benchmark compare for like-for-like FPS; do not pool unlike settings.", inline=False)
        await interaction.response.send_message(embed=e)


async def setup(bot):
    await bot.add_cog(Benchmarks(bot))
