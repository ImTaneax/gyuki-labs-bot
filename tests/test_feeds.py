from pathlib import Path

from bot.logic import feeds as F

FX = Path(__file__).parent / "fixtures"


def test_buildwatch_parse_real_snapshot():
    data = F.parse_buildwatch((FX / "buildwatch_builds.js").read_text(encoding="utf-8"))
    assert data["projects"] and all("url" in p for p in data["projects"])
    assert any("VIctory-RTX3050-4gb" in p["url"] for p in data["projects"] + data.get("lowEndRanking", []))
    top = F.top_projects(data, 3)
    assert top[0]["score"] >= top[-1]["score"]


def test_buildwatch_changes():
    old = {"projects": [{"url": "https://github.com/a/b", "name": "B", "status": "Boots", "score": 50}]}
    new = {"projects": [{"url": "https://github.com/a/b", "name": "B", "status": "Playable", "score": 60},
                        {"url": "https://github.com/c/d", "name": "D", "status": "Menus", "score": 10}]}
    kinds = sorted(e["kind"] for e in F.buildwatch_changes(old, new))
    assert kinds == ["new", "score", "status"]
    assert F.buildwatch_changes(None, new) == []   # first run posts nothing


def test_portwatch_rss_real_snapshot():
    items = F.parse_rss((FX / "portwatch_feed.xml").read_text(encoding="utf-8"))
    assert items and items[0]["title"] and items[0]["link"].startswith("https://")


def test_new_items_and_repo_url():
    items = [{"id": "3"}, {"id": "2"}, {"id": "1"}]
    assert F.new_items(set(), items, first_run_limit=1) == [{"id": "3"}]
    assert F.new_items({"1", "2"}, items) == [{"id": "3"}]
    assert F.repo_from_url("https://github.com/ImTaneax/VIctory-RTX3050-4gb") == "ImTaneax/VIctory-RTX3050-4gb"
    assert F.repo_from_url("https://example.com/x") is None


def test_release_promotion_is_not_marked_seen_early():
    pending = {"id": 123, "draft": False, "prerelease": True}
    draft = {"id": 456, "draft": True}
    assert F.release_items([pending, draft], own=True) == []
    promoted = {**pending, "prerelease": False}
    assert F.release_items([promoted], own=True) == [{"id": "123", "r": promoted}]
    assert F.release_items([pending], own=False) == [{"id": "123", "r": pending}]


def test_buildwatch_poll_dedup_after_failed_save(monkeypatch):
    """Regression: a sent Darner transition cannot repeat after a failed state save."""
    import asyncio
    import json
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from bot.cogs import feeds as cog

    class Channel:
        def __init__(self):
            self.messages = []

        async def history(self, **kwargs):
            for message in reversed(self.messages):
                yield message

        async def send(self, *, embed, allowed_mentions):
            self.messages.append(SimpleNamespace(author=SimpleNamespace(id=42), embeds=[embed]))

    async def scenario():
        ch = Channel()
        monkeypatch.setattr(cog.discord, "TextChannel", Channel)
        f = cog.Feeds.__new__(cog.Feeds)
        f.bot = SimpleNamespace(channel=lambda key: ch, user=SimpleNamespace(id=42),
                                status_data={"project": {"repo": "ours/repo"}})
        f.cfg = {"follow_top_projects": 0}
        old = {"projects": [{"url": "https://github.com/x/darner", "name": "Darner", "status": "Playable", "score": 78}]}
        new = {"projects": [{**old["projects"][0], "score": 82},
                            {"url": "https://github.com/x/new", "name": "New", "status": "Boots", "score": 20}]}
        f.get = AsyncMock(return_value="window.BUILDWATCH_DATA = " + json.dumps(new) + ";")
        f.state = AsyncMock(return_value=old)
        f.save = AsyncMock(side_effect=RuntimeError("storage unavailable"))
        import pytest
        with pytest.raises(RuntimeError, match="storage unavailable"):
            await f.check_buildwatch()
        assert len(ch.messages) == 2  # score transition AND new project (no KeyError)
        assert "78 → **82**" in ch.messages[0].embeds[0].description
        f.save = AsyncMock()
        await f.check_buildwatch()
        await f.check_buildwatch()
        assert len(ch.messages) == 2
        f.save.assert_awaited()
        # A genuinely different transition is still delivered.
        new["projects"][0]["score"] = 85
        f.state = AsyncMock(return_value={"projects": [{**old["projects"][0], "score": 82}, new["projects"][1]]})
        f.get = AsyncMock(return_value="window.BUILDWATCH_DATA = " + json.dumps(new) + ";")
        await f.check_buildwatch()
        assert len(ch.messages) == 3
        assert "82 → **85**" in ch.messages[-1].embeds[0].description
        # A missing destination must fail closed, not spill into github-feed.
        f.bot.channel = lambda key: None
        with pytest.raises(RuntimeError, match="Dedicated BuildWatch"):
            await f.check_buildwatch()

    asyncio.run(scenario())


def test_portwatch_cgbj_tracker_only_changes():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from bot.cogs.feeds import Feeds

    async def scenario():
        f = Feeds.__new__(Feeds)
        current = {"efforts": [{"id": "cgbj", "gta": {"fps": 25, "story": 0.8, "stability": 0.85}}]}
        f.get = AsyncMock(return_value=current)
        state = {}
        async def read(key, default):
            return state.get(key, default)
        async def save(key, value):
            state[key] = value
        f.state, f.save = read, save
        f.send_buildwatch = AsyncMock()
        await f.check_portwatch_tracker()
        await f.check_portwatch_tracker()
        assert f.send_buildwatch.await_count == 0
        current["efforts"][0]["gta"]["fps"] = 27
        await f.check_portwatch_tracker()
        await f.check_portwatch_tracker()
        assert f.send_buildwatch.await_count == 1
        e = f.send_buildwatch.call_args.args[0]
        assert "25 → 27" in e.description
        assert e.url == "https://portwatch-vi.xyz/#effort-cgbj"
        current["efforts"] = []
        import pytest
        with pytest.raises(RuntimeError, match="CGBJ tracker record unavailable"):
            await f.check_portwatch_tracker()
        assert state["portwatch-cgbj-v1"]["fps"] == 27
    asyncio.run(scenario())
