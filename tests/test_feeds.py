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
