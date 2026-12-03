"""Pure helpers for bounded community reports. No wallet or role effects."""
import datetime as dt
import re
from collections import Counter

PUBLIC_REPOS=("ImTaneax/VIctory-RTX3050-4gb","ImTaneax/gyuki-labs-bot")
DIAGNOSTICS={
    "startup": ("first-start-slow","which-build"),
    "textures": ("missing-heads","white-picture"),
    "memory": ("memory-warning","requirements"),
    "performance": ("first-start-slow","memory-warning","fps-30"),
    "hardware": ("requirements","amd-gtx"),
}

def achievements(level, verified, helpers):
    return [(name,current,target) for name,current,target in (
        ("Community Member",level,1),("Active Member",level,10),
        ("Veteran",level,30),("Verified Tester",verified,1),
        ("Research Contributor",verified,5),("Helpful Member",helpers,5),
    )]

def event_window(start, now):
    seconds=(start-now).total_seconds()
    return 0 < seconds <= 3600

def week_start(now):
    return (now.date()-dt.timedelta(days=now.weekday())).isoformat()

def public_commit(repo, item):
    if repo not in PUBLIC_REPOS:
        raise ValueError("Not an allowlisted public repository")
    sha=item.get("sha","")
    if not re.fullmatch(r"[a-f0-9]{40}",sha):
        raise ValueError("Invalid commit")
    # Only public commit identity/link; no authors or arbitrary user text.
    return f"[{sha[:7]}](https://github.com/{repo}/commit/{sha})"

def coverage(rows):
    counts=Counter(r["verification"] for r in rows)
    # No mixed-settings FPS median or member identifiers in public summary.
    return {k:counts[k] for k in ("dev_verified","reproduced","self_reported","not_comparable")}
