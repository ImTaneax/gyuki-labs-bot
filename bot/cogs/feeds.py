"""Live feeds: own GitHub repo, other top projects, BuildWatch rankings, PortWatch news.

Polling with conservative intervals (unauthenticated GitHub API: 60 requests/hour).
State is kept in the database so nothing is posted twice, also across restarts.
"""
from __future__ import annotations

import json
import logging

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

from glinfra import embeds as E

from ..app import embed, staff_only
from ..logic.feeds import buildwatch_changes, new_items, parse_buildwatch, parse_rss, repo_from_url, top_projects

log = logging.getLogger("gyuki.feeds")
UA = {"User-Agent": "gyuki-labs-bot (community feed)", "Accept": "application/vnd.github+json"}


class Feeds(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cfg = bot.cfg.get("feeds", {})
        self.session: aiohttp.ClientSession | None = None
        self.own_repo.change_interval(minutes=self.cfg.get("own_repo_minutes", 10))
        self.watchers.change_interval(minutes=self.cfg.get("trackers_minutes", 30))
        self.own_repo.start()
        self.watchers.start()

    async def cog_unload(self):
        self.own_repo.cancel()
        self.watchers.cancel()
        if self.session:
            await self.session.close()

    # ---------------------------------------------------------------- state + http
    async def state(self, key: str, default):
        row = await self.bot.db.one("SELECT value FROM feed_state WHERE key=?", key)
        return json.loads(row["value"]) if row else default

    async def save(self, key: str, value) -> None:
        await self.bot.db.run("INSERT OR REPLACE INTO feed_state(key, value) VALUES (?, ?)", key, json.dumps(value))

    async def get(self, url: str, *, as_json: bool = True):
        if self.session is None:
            self.session = aiohttp.ClientSession(headers=UA, timeout=aiohttp.ClientTimeout(total=20))
        async with self.session.get(url) as r:
            if r.status != 200:
                log.info("feed %s -> HTTP %s", url, r.status)
                return None
            return await r.json(content_type=None) if as_json else await r.text()

    async def send(self, channel_key: str, e: discord.Embed) -> None:
        # Announcement/forum channels exist only once Community is enabled: fall back to #github-feed.
        ch = self.bot.channel(channel_key) or self.bot.channel(self.cfg.get("fallback_channel", "github-feed"))
        if isinstance(ch, (discord.TextChannel, discord.Thread)):
            await ch.send(embed=e)
        elif isinstance(ch, discord.ForumChannel):
            await ch.create_thread(name=(e.title or "Update")[:100], embed=e)

    # ---------------------------------------------------------------- own repository
    @tasks.loop(minutes=10)
    async def own_repo(self):
        repo = self.bot.status_data["project"]["repo"]
        await self.check_releases(repo, self.cfg.get("own_release_channel", "releases"), own=True)
        commits = await self.get(f"https://api.github.com/repos/{repo}/commits?per_page=10")
        if not commits:
            return
        seen = set(await self.state(f"commits:{repo}", []))
        items = [{"id": c["sha"], "c": c} for c in commits]
        fresh = new_items(seen, items, first_run_limit=1)
        for it in reversed(fresh):
            c = it["c"]
            msg = c["commit"]["message"].strip()
            title, _, body = msg.partition("\n")
            e = embed(E.truncate(f"🔨 {title}", 256), E.truncate(body.strip(), 600) or None, "steel", url=c["html_url"])
            e.set_author(name=f"{repo} · commit {c['sha'][:7]}")
            await self.send(self.cfg.get("own_commit_channel", "github-feed"), e)
        await self.save(f"commits:{repo}", [i["id"] for i in items])

    async def check_releases(self, repo: str, channel_key: str, own: bool) -> None:
        rels = await self.get(f"https://api.github.com/repos/{repo}/releases?per_page=5")
        if not rels:
            return
        seen = set(await self.state(f"releases:{repo}", []))
        items = [{"id": str(r["id"]), "r": r} for r in rels if not r.get("draft")]
        for it in reversed(new_items(seen, items, first_run_limit=0)):
            r = it["r"]
            if own and r.get("prerelease"):
                continue  # experimental builds are not announced as releases
            e = embed(E.truncate(f"{'🚀' if own else '📦'} {repo.split('/')[1]} {r.get('name') or r['tag_name']}", 256),
                      E.truncate(r.get("body") or "", 900) or None, "primary" if own else "light", url=r["html_url"])
            e.set_author(name=repo)
            if not own:
                e.set_footer(text="Other project — not made by Gyuki Labs. Download only from the official GitHub page.")
            await self.send(channel_key, e)
        await self.save(f"releases:{repo}", [i["id"] for i in items])

    # ---------------------------------------------------------------- trackers + other projects
    @tasks.loop(minutes=30)
    async def watchers(self):
        await self.check_buildwatch()
        await self.check_portwatch()

    async def check_buildwatch(self):
        js = await self.get(self.cfg.get("buildwatch_url", "https://buildwatch.online/builds.js"), as_json=False)
        if not js:
            return
        try:
            data = parse_buildwatch(js)
        except ValueError:
            log.warning("BuildWatch format changed")
            return
        old = await self.state("buildwatch", None)
        for ev in buildwatch_changes(old, data):
            p = ev["project"]
            text = {"new": f"New project on BuildWatch: **{p['name']}** by {p.get('author', '?')}",
                    "status": f"**{p['name']}** status: {ev['from']} → **{p.get('status')}**",
                    "score": f"**{p['name']}** score: {ev['from']} → **{p.get('score')}**"}[ev["kind"]]
            e = embed("📡 BuildWatch update", text + (f"\n{E.truncate(p.get('desc', ''), 300)}" if ev["kind"] == "new" else ""),
                      "light", url=p["url"])
            await self.send(self.cfg.get("tracker_channel", "upstream-research"), e)
        await self.save("buildwatch", {"projects": [{k: p.get(k) for k in ("url", "name", "status", "score")}
                                                    for p in data.get("projects", [])]})
        # Follow releases of the best-rated other projects.
        own = self.bot.status_data["project"]["repo"].lower()
        for p in top_projects(data, self.cfg.get("follow_top_projects", 6)):
            repo = repo_from_url(p["url"])
            if repo and repo.lower() != own:
                await self.check_releases(repo, self.cfg.get("tracker_channel", "upstream-research"), own=False)

    async def check_portwatch(self):
        xml = await self.get(self.cfg.get("portwatch_rss", "https://portwatch-vi.xyz/news/feed.xml"), as_json=False)
        if not xml:
            return
        try:
            items = parse_rss(xml)
        except Exception:  # malformed XML from a third-party site
            log.warning("PortWatch feed could not be parsed")
            return
        excluded = {c.lower() for c in self.cfg.get("portwatch_exclude_categories", ["Leak"])}
        seen = set(await self.state("portwatch", []))
        for it in reversed(new_items(seen, items, first_run_limit=3)):
            if it["category"].lower() in excluded:
                continue  # our rules forbid spreading leaks; such news is not reposted
            e = embed(E.truncate(f"📰 {it['title']}", 256), E.truncate(it["summary"], 400) or None, "steel", url=it["link"])
            e.set_author(name=f"PortWatch VI{' · ' + it['category'] if it['category'] else ''}")
            e.set_footer(text="Third-party news. Never download builds or game files from links in news — official sources only.")
            await self.send(self.cfg.get("news_channel", "media"), e)
        await self.save("portwatch", [i["id"] for i in items][:200])

    @own_repo.before_loop
    @watchers.before_loop
    async def _wait(self):
        await self.bot.wait_until_ready()

    # ---------------------------------------------------------------- commands
    @app_commands.command(description="Current BuildWatch ranking of the community builds")
    @app_commands.checks.cooldown(2, 60)
    async def buildwatch(self, interaction: discord.Interaction):
        await interaction.response.defer()
        js = await self.get(self.cfg.get("buildwatch_url", "https://buildwatch.online/builds.js"), as_json=False)
        if not js:
            await interaction.followup.send("BuildWatch is not reachable right now.")
            return
        data = parse_buildwatch(js)
        own = self.bot.status_data["project"]["repo_url"].lower()
        lines = []
        for i, p in enumerate(top_projects(data, 10), 1):
            mark = " ← **ours**" if p["url"].lower() == own else ""
            lines.append(f"`{i:>2}.` [{p['name']}]({p['url']}) — score **{p.get('score')}** · {p.get('status', '?')} · "
                         f"{p.get('vendor', '?').upper()}{mark}")
        low = data.get("lowEndRanking", [])
        if low:
            pos = next((i for i, x in enumerate(low, 1) if x["url"].lower() == own), None)
            lines.append(f"\nLow-end ranking: " + (f"VIctory-RTX3050-4gb is **#{pos}** of {len(low)}" if pos else "not listed"))
        e = embed("📡 BuildWatch ranking", "\n".join(lines), "light", url="https://buildwatch.online/")
        e.set_footer(text=f"Source: buildwatch.online (third party) · updated {data.get('updated', '?')}")
        await interaction.followup.send(embed=e)

    @app_commands.command(description="Owner/staff: share a post (e.g. a tweet) nicely in a channel")
    @staff_only("staff")
    @app_commands.choices(channel=[app_commands.Choice(name=n, value=n) for n in ("announcements", "media", "development-progress")])
    async def share(self, interaction: discord.Interaction, url: str, channel: app_commands.Choice[str], note: str | None = None):
        if not url.startswith("https://"):
            await interaction.response.send_message("Please paste a full https:// link.", ephemeral=True)
            return
        # fxtwitter/fixupx give rich previews for X posts without an API key.
        preview = url.replace("://x.com/", "://fixupx.com/").replace("://twitter.com/", "://fxtwitter.com/")
        ch = self.bot.channel(channel.value)
        if not isinstance(ch, discord.TextChannel):
            await interaction.response.send_message(f"#{channel.value} does not exist yet.", ephemeral=True)
            return
        await ch.send(content=(f"{discord.utils.escape_mentions(note)}\n" if note else "") + preview)
        await interaction.response.send_message(f"Shared in {ch.mention}.", ephemeral=True)

    @app_commands.command(description="Staff: check all feeds now")
    @staff_only("moderators")
    async def feedsync(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await self.own_repo()
        await self.watchers()
        await interaction.followup.send("Feeds checked.", ephemeral=True)


async def setup(bot):
    await bot.add_cog(Feeds(bot))
