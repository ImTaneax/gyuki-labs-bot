"""Ticket categories and status workflow."""
from __future__ import annotations

CATEGORIES = {
    "installation": ("📦", "Installation"),
    "game-start": ("🚀", "Game does not start"),
    "black-screen": ("⬛", "Black screen"),
    "shader-precache": ("🧊", "Shader pre-caching"),
    "pipeline-warmup": ("🔥", "Pipeline warm-up"),
    "performance": ("📉", "Performance"),
    "graphics": ("🖼️", "Textures and graphics"),
    "crash": ("💥", "Crash"),
    "input": ("🎮", "Controller and keyboard"),
    "hardware": ("🖥️", "Hardware compatibility"),
    "other": ("❓", "Other"),
}
STATUSES = ["open", "waiting", "investigating", "reproduced", "fix_in_development", "fixed", "closed"]
STATUS_LABELS = {
    "open": "🟢 Open", "waiting": "⏳ Waiting for information", "investigating": "🔎 Investigating",
    "reproduced": "🔁 Reproduced", "fix_in_development": "🛠️ Fix in development", "fixed": "✅ Fixed",
    "closed": "🔒 Closed",
}
# Tag names on the bug-reports forum that mirror these statuses.
FORUM_TAG = {"open": "Open", "waiting": "Waiting for information", "investigating": "Investigating",
             "reproduced": "Reproduced", "fix_in_development": "Fix in development", "fixed": "Fixed",
             "closed": "Closed"}


def can_transition(old: str, new: str) -> bool:
    if old == new or new not in STATUSES:
        return False
    if old == "closed":
        return new == "open"  # reopen only
    return True
