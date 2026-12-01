"""Level curve and anti-farming rules (pure logic, no Discord imports)."""
from __future__ import annotations

import random
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field


def xp_for_level(level: int) -> int:
    """XP needed to go from `level` to `level + 1`."""
    return 5 * level * level + 50 * level + 100


def level_from_xp(total: int) -> tuple[int, int, int]:
    """Return (level, xp into current level, xp needed for next level)."""
    level = 0
    while total >= xp_for_level(level):
        total -= xp_for_level(level)
        level += 1
    return level, total, xp_for_level(level)


_URL = re.compile(r"https?://\S+")
_EMOJI = re.compile(r"<a?:\w+:\d+>|[\U0001F000-\U0001FAFF☀-➿]")


def meaningful_length(content: str) -> int:
    text = _EMOJI.sub("", _URL.sub("", content or ""))
    return len(re.sub(r"\s+", " ", text).strip())


@dataclass
class AntiFarm:
    cooldown: int = 60
    min_length: int = 8
    duplicate_window: int = 10
    _last: dict[int, float] = field(default_factory=dict)
    _recent: dict[int, deque] = field(default_factory=lambda: defaultdict(deque))

    def check(self, user_id: int, content: str, now: float | None = None) -> str | None:
        """None if the message may earn XP, otherwise the reason it does not."""
        now = time.time() if now is None else now
        norm = re.sub(r"\s+", " ", (content or "").lower()).strip()
        recent = self._recent[user_id]
        duplicate = norm in recent
        recent.append(norm)
        while len(recent) > self.duplicate_window:
            recent.popleft()
        if meaningful_length(content) < self.min_length:
            return "too short"
        if duplicate:
            return "duplicate"
        if user_id in self._last and now - self._last[user_id] < self.cooldown:
            return "cooldown"
        self._last[user_id] = now
        return None


def roll_xp(low: int, high: int, multiplier: float = 1.0, rng: random.Random | None = None) -> int:
    return int(round((rng or random).randint(low, high) * multiplier))


def apply_daily_cap(gained_today: int, amount: int, cap: int) -> int:
    return max(0, min(amount, cap - gained_today))


def reward_roles_for(level: int, level_roles: dict[int, str]) -> list[str]:
    """All reward roles a member at `level` should hold (cumulative)."""
    return [name for lvl, name in sorted(level_roles.items()) if level >= int(lvl)]
