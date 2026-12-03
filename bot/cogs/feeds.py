"""Live feeds: own GitHub repo, other top projects, BuildWatch rankings, PortWatch news.

Polling with conservative intervals (unauthenticated GitHub API: 60 requests/hour).
State is kept in the database for duplicate suppression; own releases also check channel history.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands, tasks

from glinfra import embeds as E

from ..app import embed, staff_only
from ..logic.feeds import buildwatch_changes, new_items, parse_buildwatch, parse_rss, release_items, repo_from_url, top_projects

log = logging.getLogger("gyuki.feeds")
UA = {"User-Agent": "gyuki-labs-bot (community feed)", "Accept": "application/vnd.github+json"}


class Feeds(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.cfg = bot.cfg.get("feeds", {})
        self.session: aiohttp.ClientSession | None = None
        self.health = {}
        self._own_lock = asyncio.Lock()
        self._watch_lock = asyncio.Lock()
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

    async def send(self, channel_key: str, e: discord.Embed, *, own_release: bool = False) -> None:
        ch = self.bot.channel(channel_key)
        if own_release:
            # One designated release channel. Fail closed if its history is unavailable.
            if not isinstance(ch, discord.TextChannel):
                raise RuntimeError("Dedicated release channel unavailable")
            count = 0
            async for message in ch.history(limit=1001):
                count += 1
                if (message.author.bot or message.webhook_id) and (
                    any(item.url == e.url for item in message.embeds)
                    or e.url in message.content.replace("<", " ").replace(">", " ").split()
                ):
                    return
            if count > 1000:
                raise RuntimeError("Release history limit reached; refusing duplicate risk")
            await ch.send(embed=e, allowed_mentions=discord.AllowedMentions.none())
            return
        ch = ch or self.bot.channel(self.cfg.get("fallback_channel", "github-feed"))
        if isinstance(ch, (discord.TextChannel, discord.Thread)):
            await ch.send(embed=e, allowed_mentions=discord.AllowedMentions.none())
        elif isinstance(ch, discord.ForumChannel):
            await ch.create_thread(name=(e.title or "Update")[:100], embed=e,
                                   allowed_mentions=discord.AllowedMentions.none())
        else:
            raise RuntimeError("Feed channel unavailable")

    async def _isolated(self, name, operation, *args, **kwargs):
        """One broken source must not permanently stop a scheduled feed."""
        try:
            await operation(*args, **kwargs)
            self.health[name] = 'OK · ' + dt.datetime.now(dt.timezone.utc).isoformat(timespec='minutes')
            return True
        except Exception as exc:
            # Avoid logging untrusted remote payloads, private URLs or credentials.
            self.health[name] = "FAILED (" + type(exc).__name__ + ") · " + dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
            log.warning("Feed %s failed (%s); retry on next cycle", name, type(exc).__name__)
            return False

    # ---------------------------------------------------------------- own repository
    @tasks.loop(minutes=10)
    async def own_repo(self):
        async with self._own_lock:
            repo = self.bot.status_data["project"]["repo"]
            release_ok = True
            if self.cfg.get("own_releases_enabled", True):
                release_ok = await self._isolated("own releases", self.check_releases, repo,
                                                  self.cfg.get("own_release_channel", "releases"), own=True)
            commits_ok = await self._isolated("own commits", self.check_commits, repo)
            return release_ok and commits_ok

    async def check_commits(self, repo):
        commits = await self.get(f"https://api.github.com/repos/{repo}/commits?per_page=10")
        if commits is None:
            raise RuntimeError("Commit source unavailable")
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
            seen.add(it["id"])
            await self.save(f"commits:{repo}", sorted(seen))
        await self.save(f"commits:{repo}", [i["id"] for i in items])

    async def check_releases(self, repo: str, channel_key: str, own: bool) -> None:
        rels = await self.get(f"https://api.github.com/repos/{repo}/releases?per_page=5")
        if rels is None:
            raise RuntimeError("Release source unavailable")
        if not rels:
            return
        # Separate the old state format, which also marked skipped pre-releases as seen.
        key = f"stable-releases-v2:{repo}" if own else f"releases:{repo}"
        previous = await self.state(key, None)
        items = release_items(rels, own=own)
        if previous is None and own:
            # Seed only already announced stable releases, not drafts or pre-releases.
            # First start is intentionally quiet, preserving the existing behavior.
            await self.save(key, [i["id"] for i in items])
            return
        seen = set(previous or [])
        fresh = ([i for i in items if i["id"] not in seen]
                 if previous is not None else new_items(seen, items, first_run_limit=0))
        for it in reversed(fresh):
            r = it["r"]
            e = embed(E.truncate(f"{'🚀' if own else '📦'} {repo.split('/')[1]} {r.get('name') or r['tag_name']}", 256),
                      E.truncate(r.get("body") or "", 900) or None, "primary" if own else "light", url=r["html_url"])
            e.set_author(name=repo)
            if not own:
                e.set_footer(text="Other project — not made by Gyuki Labs. Download only from the official GitHub page.")
            await self.send(channel_key, e, own_release=own)
            seen.add(it["id"])
            await self.save(key, sorted(seen))
        await self.save(key, [i["id"] for i in items])

    # ---------------------------------------------------------------- trackers + other projects
    @tasks.loop(minutes=30)
    async def watchers(self):
        async with self._watch_lock:
            build_ok = await self._isolated("BuildWatch", self.check_buildwatch)
            news_ok = await self._isolated("PortWatch", self.check_portwatch)
            tracker_ok = await self._isolated("PortWatch CGBJ", self.check_portwatch_tracker)
            return build_ok and news_ok and tracker_ok

    async def send_buildwatch(self, e: discord.Embed) -> None:
        """Recover safely from partial sends/failed database saves and repeated source transitions."""
        ch = self.bot.channel(self.cfg.get("tracker_channel", "upstream-research"))
        if not isinstance(ch, discord.TextChannel):
            raise RuntimeError("Dedicated BuildWatch channel unavailable")
        # No fallback to other public channels. Old embeds have no explicit dedup marker,
        # so match their exact title, project URL and description. Suppress identical
        # transitions for 48 hours, even if an upstream source briefly oscillates.
        cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=48)
        count = 0
        async for message in ch.history(limit=1001, after=cutoff, oldest_first=False):
            count += 1
            if message.author.id == self.bot.user.id and any(
                (item.title, item.url, item.description) == (e.title, e.url, e.description)
                for item in message.embeds
            ):
                return
        if count > 1000:
            raise RuntimeError("BuildWatch history limit reached; refusing duplicate risk")
        await ch.send(embed=e, allowed_mentions=discord.AllowedMentions.none())

    async def check_buildwatch(self):
        js = await self.get(self.cfg.get("buildwatch_url", "https://buildwatch.online/builds.js"), as_json=False)
        if not js:
            raise RuntimeError("BuildWatch source unavailable")
        data = parse_buildwatch(js)
        if not isinstance(data.get("projects"), list) or not data["projects"]:
            raise RuntimeError("BuildWatch project snapshot empty or invalid")
        old = await self.state("buildwatch", None)
        for ev in buildwatch_changes(old, data):
            p = ev["project"]
            # Do not eagerly evaluate transition fields for new-project events.
            if ev["kind"] == "new":
                text = f"New project on BuildWatch: **{p['name']}** by {p.get('author', '?')}\n{E.truncate(p.get('desc', ''), 300)}"
            elif ev["kind"] in {"status", "score"}:
                field = ev["kind"]
                text = f"**{p['name']}** {field}: {ev['from']} → **{p.get(field)}**"
            else:
                raise ValueError("Unknown BuildWatch event")
            e = embed("📡 BuildWatch update", text, "light", url=p["url"])
            await self.send_buildwatch(e)
        await self.save("buildwatch", {"projects": [{k: p.get(k) for k in ("url", "name", "status", "score")}
                                                    for p in data.get("projects", [])]})
        # Follow releases of the best-rated other projects.
        own = self.bot.status_data["project"]["repo"].lower()
        for p in top_projects(data, self.cfg.get("follow_top_projects", 6)):
            repo = repo_from_url(p["url"])
            if repo and repo.lower() != own:
                await self._isolated("upstream releases", self.check_releases,
                                     repo, self.cfg.get("tracker_channel", "upstream-research"), own=False)

    async def check_portwatch_tracker(self):
        """Track the requested CGBJ record; publish only substantive tracker changes."""
        data = await self.get("https://portwatch-vi.xyz/data/tracker.json")
        if not isinstance(data, dict) or not isinstance(data.get("efforts"), list):
            raise RuntimeError("PortWatch tracker unavailable")
        matches = [p for p in data["efforts"] if isinstance(p, dict) and p.get("id") == "cgbj"]
        if len(matches) != 1 or not isinstance(matches[0].get("gta"), dict):
            raise RuntimeError("CGBJ tracker record unavailable")
        p = matches[0]
        fields = ("world", "playable", "story", "render", "fps", "stability")
        def scalar(v):
            return v if type(v) in (int, float) and 0 <= v <= 1000 else None
        current = {k: scalar(p["gta"].get(k)) for k in fields}
        current["removed"] = bool(p.get("nuked"))
        if all(current[k] is None for k in fields):
            raise RuntimeError("CGBJ tracker metrics unavailable")
        old = await self.state("portwatch-cgbj-v1", None)
        if isinstance(old, dict):
            changes = [f"**{k}**: {old.get(k)} → {current[k]}" for k in current
                       if old.get(k) != current[k]]
            if changes:
                e = embed("PortWatch · CGBJ tracker update",
                          "\n".join(changes) + "\nThird-party tracker data; not a Gyuki Labs benchmark.",
                          "light", url="https://portwatch-vi.xyz/#effort-cgbj")
                await self.send_buildwatch(e)
        await self.save("portwatch-cgbj-v1", current)

    async def check_portwatch(self):
        xml = await self.get(self.cfg.get("portwatch_rss", "https://portwatch-vi.xyz/news/feed.xml"), as_json=False)
        if not xml:
            raise RuntimeError("PortWatch source unavailable")
        items = parse_rss(xml)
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
        own_ok = await self.own_repo()
        watch_ok = await self.watchers()
        await interaction.followup.send(
            "Feeds checked." if own_ok and watch_ok else "Some feed sources failed; automatic retry next cycle.",
            ephemeral=True)


async def setup(bot):
    await bot.add_cog(Feeds(bot))
