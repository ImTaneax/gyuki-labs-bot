"""Virtual points: free, not purchasable, not transferable, no cash value."""
from __future__ import annotations

import datetime as dt


def claim_daily(last_claim: str | None, streak: int, today: dt.date, base: int, bonus: int,
                cap: int) -> tuple[int, int] | None:
    """Return (amount, new_streak) or None if already claimed today."""
    if last_claim == today.isoformat():
        return None
    yesterday = (today - dt.timedelta(days=1)).isoformat()
    new_streak = streak + 1 if last_claim == yesterday else 1
    return base + bonus * min(new_streak - 1, cap), new_streak


def can_buy(balance: int, price: int, owned: set[str], key: str) -> str | None:
    if key in owned:
        return "You already own this."
    if balance < price:
        return f"You need {price - balance} more points."
    return None


def credit(balance: int, amount: int, max_balance: int) -> int:
    return max(0, min(max_balance, balance + amount))
