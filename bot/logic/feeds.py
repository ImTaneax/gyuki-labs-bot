"""Pure parsing/diffing for the live feeds (no network, no Discord)."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime


def parse_buildwatch(js: str) -> dict:
    """builds.js is `window.BUILDWATCH_DATA = {...};` — extract the JSON object."""
    m = re.search(r"BUILDWATCH_DATA\s*=\s*(\{.*\})\s*;?\s*$", js, re.S)
    if not m:
        raise ValueError("BuildWatch data not found")
    return json.loads(m.group(1))


def buildwatch_changes(old: dict | None, new: dict) -> list[dict]:
    """Return change events between two BuildWatch snapshots (first run: no events)."""
    if not old:
        return []
    before = {p["url"].lower(): p for p in old.get("projects", [])}
    events = []
    for p in new.get("projects", []):
        prev = before.get(p["url"].lower())
        if prev is None:
            events.append({"kind": "new", "project": p})
            continue
        if prev.get("status") != p.get("status"):
            events.append({"kind": "status", "project": p, "from": prev.get("status")})
        if prev.get("score") != p.get("score"):
            events.append({"kind": "score", "project": p, "from": prev.get("score")})
    return events


def top_projects(data: dict, n: int = 10) -> list[dict]:
    return sorted(data.get("projects", []), key=lambda p: -(p.get("score") or 0))[:n]


def repo_from_url(url: str) -> str | None:
    m = re.match(r"https?://github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url.strip(), re.I)
    return m.group(1) if m else None


def parse_rss(xml_text: str) -> list[dict]:
    root = ET.fromstring(xml_text)
    items = []
    for it in root.iter("item"):
        def t(tag):
            el = it.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""
        date = t("pubDate")
        try:
            ts = parsedate_to_datetime(date).isoformat() if date else ""
        except (TypeError, ValueError):
            ts = ""
        items.append({"id": t("guid") or t("link"), "title": t("title"), "link": t("link"),
                      "category": t("category"), "summary": re.sub(r"<[^>]+>", "", t("description"))[:400], "date": ts})
    return items


def new_items(seen: set[str], items: list[dict], key: str = "id", first_run_limit: int = 0) -> list[dict]:
    """Items not seen before. On the very first run (empty `seen`) post at most `first_run_limit`."""
    fresh = [i for i in items if i[key] not in seen]
    if not seen:
        return fresh[:first_run_limit]
    return fresh


def release_items(releases: list[dict], *, own: bool) -> list[dict]:
    """Only track eligible releases; a promoted pre-release becomes a new stable item."""
    return [{"id": str(r["id"]), "r": r} for r in releases
            if not r.get("draft") and not (own and r.get("prerelease"))]
