#!/usr/bin/env python3
"""Post GitHub project events to Discord as branded embeds (stdlib only).

Copied into the project repository as .github/scripts/discord_notify.py and run
by the workflows next to it. Modes:

  release    a published GitHub release            -> #releases
  issue      an opened / important closed issue     -> #github-feed
  pr         a merged pull request labelled         -> #github-feed
  milestone  a manually entered, verified result    -> #development-progress

Safety rules built in:
  * drafts and pre-releases are never announced as releases; neither are tags
    that look experimental (exp, nightly, test, wip, dev) unless --allow-prerelease;
  * a tag that was already announced (state file) is skipped -> no duplicates;
  * only public information from the GitHub event is used; text is trimmed and
    @everyone/@here/role pings in user text are neutralised;
  * the webhook URL comes from an environment variable and is never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

COLORS = {"release": 0xFF2E88, "issue": 0x00E5FF, "issue_closed": 0x2ED47A, "pr": 0x7C5CFF, "milestone": 0xFF7A59}
FOOTER = "Gyuki Labs · independent project · not affiliated with Rockstar Games"
EXPERIMENTAL = re.compile(r"(?i)(^|[-_.])(exp|experimental|nightly|test|wip|dev|draft)([-_.]|\d|$)")
SECTION_ALIASES = {
    "improvements": ("improvement", "added", "new", "changed", "what changed", "highlights", "features"),
    "fixes": ("fix", "fixed", "bug"),
    "performance": ("performance", "measured", "benchmark", "fps"),
    "limitations": ("known issue", "known limitation", "limitation", "caveat", "not working"),
}
SHA_RE = re.compile(r"\b[0-9a-fA-F]{64}\b")


def neutralise(text: str) -> str:
    text = text.replace("@everyone", "@​everyone").replace("@here", "@​here")
    return re.sub(r"<@&?(\d+)>", "@mention", text)


def trim(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def parse_sections(body: str) -> dict[str, str]:
    """Split a release body by markdown headings (#..###### or **Bold:** lines)."""
    sections: dict[str, list[str]] = {"_intro": []}
    current = "_intro"
    for line in (body or "").splitlines():
        m = re.match(r"^\s*(#{1,6}\s+(.+?)|\*\*(.+?)\*\*:?)\s*$", line)
        if m:
            heading = (m.group(2) or m.group(3) or "").strip().rstrip(":").lower()
            current = next((k for k, aliases in SECTION_ALIASES.items() if any(a in heading for a in aliases)), heading)
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items() if "\n".join(v).strip()}


def is_experimental(release: dict) -> bool:
    return bool(release.get("prerelease") or release.get("draft") or EXPERIMENTAL.search(release.get("tag_name", "")))


def release_payload(release: dict, sha256: dict[str, str] | None = None, role_id: str | None = None) -> dict:
    sec = parse_sections(release.get("body") or "")
    tag = release["tag_name"]
    name = release.get("name") or tag
    fields = []
    for key, label in (("improvements", "Improvements"), ("fixes", "Fixed"),
                       ("performance", "Measured performance"), ("limitations", "Known limitations")):
        if sec.get(key):
            fields.append({"name": label, "value": trim(neutralise(sec[key]), 1024)})
    hashes = dict(sha256 or {})
    if not hashes:  # fall back to hashes written in the release notes
        for line in (release.get("body") or "").splitlines():
            m = SHA_RE.search(line)
            if m:
                label = re.sub(r"[`*:_]|sha-?256", "", line.replace(m.group(0), ""), flags=re.I).strip(" -|") or "SHA-256"
                hashes[label[:60]] = m.group(0).lower()
    if hashes:
        fields.append({"name": "SHA-256", "value": trim("\n".join(f"`{k}`\n`{v}`" for k, v in hashes.items()), 1024)})
    if not any(f["name"] == "Measured performance" for f in fields):
        fields.append({"name": "Measured performance", "value": "No new measurement in this release's notes."})
    intro = sec.get("_intro") or "A new release is available."
    embed = {
        "title": trim(f"VIctory {name}", 256),
        "url": release["html_url"],
        "color": COLORS["release"],
        "description": trim(neutralise(intro), 1500) + "\n\n**Download only from the official GitHub release page.**",
        "fields": fields[:25],
        "footer": {"text": FOOTER},
        "timestamp": release.get("published_at"),
    }
    payload = {
        "username": "Gyuki Labs Releases",
        "embeds": [embed],
        "components": [],
        "allowed_mentions": {"parse": [], "roles": [role_id] if role_id else []},
    }
    if role_id:
        payload["content"] = f"<@&{role_id}> {tag} is out."
    return payload


def issue_payload(event: dict) -> dict | None:
    issue, action = event["issue"], event["action"]
    labels = {l["name"].lower() for l in issue.get("labels", [])}
    if "pull_request" in issue:
        return None
    if action == "closed" and not ({"important", "announce"} & labels):
        return None
    if action not in ("opened", "closed"):
        return None
    color = COLORS["issue_closed"] if action == "closed" else COLORS["issue"]
    verb = "closed" if action == "closed" else "opened"
    return {"username": "Gyuki Labs GitHub", "allowed_mentions": {"parse": []}, "embeds": [{
        "title": trim(f"Issue #{issue['number']} {verb}: {issue['title']}", 256),
        "url": issue["html_url"], "color": color,
        "description": trim(neutralise(issue.get("body") or ""), 600) if action == "opened" else None,
        "fields": [{"name": "Labels", "value": ", ".join(sorted(labels)) or "none", "inline": True}],
        "footer": {"text": FOOTER}}]}


def pr_payload(event: dict) -> dict | None:
    pr = event["pull_request"]
    labels = {l["name"].lower() for l in pr.get("labels", [])}
    if event["action"] != "closed" or not pr.get("merged") or "announce" not in labels:
        return None
    return {"username": "Gyuki Labs GitHub", "allowed_mentions": {"parse": []}, "embeds": [{
        "title": trim(f"Merged #{pr['number']}: {pr['title']}", 256), "url": pr["html_url"],
        "color": COLORS["pr"], "description": trim(neutralise(pr.get("body") or ""), 800),
        "footer": {"text": FOOTER}}]}


def milestone_payload(args) -> dict:
    for name in ("label", "fps", "scenario", "hardware", "source"):
        if not getattr(args, name):
            raise SystemExit(f"--{name} is required for a milestone (only verified results are posted)")
    return {"username": "Gyuki Labs Progress", "allowed_mentions": {"parse": []}, "embeds": [{
        "title": trim(f"Road to 30 FPS — {args.label}", 256), "color": COLORS["milestone"],
        "fields": [{"name": "Median fps", "value": args.fps, "inline": True},
                   {"name": "Scenario", "value": args.scenario, "inline": True},
                   {"name": "Hardware", "value": args.hardware},
                   {"name": "Source", "value": args.source}],
        "description": "Verified developer measurement.", "footer": {"text": FOOTER}}]}


def post(webhook: str, payload: dict, dry: bool) -> None:
    payload = {k: v for k, v in payload.items() if v is not None}
    for e in payload.get("embeds", []):
        for k in [k for k, v in e.items() if v in (None, "", [])]:
            del e[k]
    if dry:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    req = urllib.request.Request(webhook + ("&" if "?" in webhook else "?") + "wait=true",
                                 data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "gyuki-labs-discord-notify/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            print(f"posted (HTTP {resp.status})")
    except urllib.error.HTTPError as exc:  # never echo the URL
        raise SystemExit(f"Discord returned HTTP {exc.code}: {exc.read()[:300]!r}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["release", "issue", "pr", "milestone"])
    ap.add_argument("--event", default=os.environ.get("GITHUB_EVENT_PATH"), help="GitHub event JSON")
    ap.add_argument("--release-json", help="release object JSON (manual runs)")
    ap.add_argument("--sha256-json", help='{"victory.exe": "<hash>"} computed from the release assets')
    ap.add_argument("--state-file", help="file listing tags already announced (one per line)")
    ap.add_argument("--allow-prerelease", action="store_true")
    ap.add_argument("--force", action="store_true", help="announce even if the tag is in the state file")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--webhook-env", default="DISCORD_WEBHOOK_URL")
    for name in ("label", "fps", "scenario", "hardware", "source"):
        ap.add_argument(f"--{name}")
    args = ap.parse_args(argv)

    webhook = os.environ.get(args.webhook_env, "")
    if not webhook and not args.dry_run:
        print(f"{args.webhook_env} is not set; nothing posted.")
        return 0

    if args.mode == "milestone":
        post(webhook, milestone_payload(args), args.dry_run)
        return 0

    event = json.loads(Path(args.event).read_text(encoding="utf-8")) if args.event else {}
    if args.mode == "release":
        release = json.loads(Path(args.release_json).read_text()) if args.release_json else event.get("release")
        if not release:
            raise SystemExit("no release in event")
        if is_experimental(release) and not args.allow_prerelease:
            print(f"{release['tag_name']}: pre-release/draft/experimental -> not announced")
            return 0
        state = Path(args.state_file) if args.state_file else None
        seen = set(state.read_text().split()) if state and state.exists() else set()
        if release["tag_name"] in seen and not args.force:
            print(f"{release['tag_name']}: already announced -> skipped")
            return 0
        sha = json.loads(Path(args.sha256_json).read_text()) if args.sha256_json and Path(args.sha256_json).exists() else None
        post(webhook, release_payload(release, sha, os.environ.get("DISCORD_RELEASE_ROLE_ID") or None), args.dry_run)
        if state and not args.dry_run:
            state.parent.mkdir(parents=True, exist_ok=True)
            state.write_text("\n".join(sorted(seen | {release["tag_name"]})) + "\n")
        return 0

    payload = issue_payload(event) if args.mode == "issue" else pr_payload(event)
    if payload is None:
        print("event filtered out (not announced)")
        return 0
    post(webhook, payload, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
