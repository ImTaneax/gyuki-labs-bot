import datetime as dt
import random

import pytest

from bot.logic import benchmarks as B
from bot.logic import economy, games, tickets, xp
from glinfra import embeds as E
from glinfra.sanitize import sanitize


def test_level_curve():
    assert xp.level_from_xp(0) == (0, 0, 100)
    assert xp.level_from_xp(100)[0] == 1
    assert xp.level_from_xp(99)[0] == 0


def test_antifarm():
    f = xp.AntiFarm(cooldown=60, min_length=8, duplicate_window=3)
    assert f.check(1, "hi", 0) == "too short"
    assert f.check(1, "this is a real message", 0) is None
    assert f.check(1, "another real message", 10) == "cooldown"
    assert f.check(1, "this is a real message", 100) == "duplicate"
    assert f.check(1, "https://example.com 😀", 200) == "too short"
    assert f.check(1, "a fresh helpful answer", 200) is None


def test_daily_cap_and_rewards():
    assert xp.apply_daily_cap(1490, 20, 1500) == 10
    assert xp.apply_daily_cap(1500, 20, 1500) == 0
    assert xp.reward_roles_for(12, {1: "Member", 10: "Active Member", 30: "Veteran"}) == ["Member", "Active Member"]


def test_daily_streak():
    d = dt.date(2026, 12, 1)
    assert economy.claim_daily(None, 0, d, 100, 10, 7) == (100, 1)
    assert economy.claim_daily("2026-11-30", 3, d, 100, 10, 7) == (130, 4)
    assert economy.claim_daily("2026-11-20", 9, d, 100, 10, 7) == (100, 1)
    assert economy.claim_daily("2026-12-01", 1, d, 100, 10, 7) is None


def test_shop():
    assert economy.can_buy(100, 500, set(), "x")
    assert economy.can_buy(600, 500, {"x"}, "x") == "You already own this."
    assert economy.can_buy(600, 500, set(), "x") is None
    assert economy.credit(10, -50, 1000) == 0


def test_tictactoe():
    g = games.TicTacToe((1, 2))
    assert g.play(2, 0) == "not your turn"
    for uid, cell in [(1, 0), (2, 3), (1, 1), (2, 4), (1, 2)]:
        assert g.play(uid, cell) == "ok"
    assert g.winner() == 1
    assert g.play(2, 5) == "over"


def test_connect_four_diagonal():
    g = games.ConnectFour((1, 2))
    for uid, col in [(1, 0), (2, 1), (1, 1), (2, 2), (1, 2), (2, 3), (1, 2), (2, 3), (1, 3), (2, 0), (1, 3)]:
        assert g.drop(uid, col) == "ok"
    assert g.winner() == 1


def test_blackjack_values_and_payout():
    assert games.hand_value(["A♠", "K♥"]) == 21
    assert games.hand_value(["A♠", "A♥", "9♦"]) == 21
    assert games.hand_value(["K♠", "Q♥", "5♦"]) == 25
    for seed in range(200):
        g = games.Blackjack(100, rng=random.Random(seed))
        g.stand()
        assert g.finished and g.payout() in (-100, 0, 100, 150)
        assert games.hand_value(g.dealer) >= 17


def test_roulette_and_slots_fair():
    assert games.roulette_payout("red", None, 1, 10) == 10
    assert games.roulette_payout("red", None, 0, 10) == -10
    assert games.roulette_payout("number", 17, 17, 10) == 350
    assert games.slots_payout(["7️⃣"] * 3, 10) == 200
    assert games.slots_payout(["🍒", "🍒", "🍋"], 10) == 0
    assert games.slots_payout(["🍒", "🔔", "🍋"], 10) == -10


def test_benchmark_validation_and_summary():
    hw = B.parse_hardware("RTX 3050 Laptop", "4", "i5-12450H", "16", "v0.1.0")
    assert hw["vram_gb"] == 4
    with pytest.raises(B.BenchmarkError):
        B.parse_result("10", "20", "1920x1080", "", "walking downtown")
    with pytest.raises(B.BenchmarkError):
        B.parse_result("10", "", "1080p", "", "walking downtown")
    r = B.parse_result("8.3", "5", "1113x626->1920x1080", "Series S", "walking downtown")
    assert r["avg_fps"] == 8.3
    rows = [{"gpu": "A", "avg_fps": 8, "verification": "dev_verified"}, {"gpu": "A", "avg_fps": 10, "verification": "self_reported"},
            {"gpu": "B", "avg_fps": 99, "verification": "not_comparable"}]
    s = B.summarize(rows)
    assert s == {"A": {"count": 2, "median_fps": 9.0, "min_fps": 8, "max_fps": 10, "best_verification": "dev_verified"}}


def test_ticket_transitions():
    assert tickets.can_transition("open", "investigating")
    assert not tickets.can_transition("closed", "fixed")
    assert tickets.can_transition("closed", "open")


def test_sanitize():
    text = (r"C:\Users\Steven\AppData\log.txt ip 192.168.1.20 mail a.b@example.com token=abc123 "
            "https://discord.com/api/webhooks/123/abcDEF ghp_" + "a" * 36)
    out = sanitize(text, extra_names=("Steven",))
    for secret in ("Steven", "192.168.1.20", "a.b@example.com", "abc123", "abcDEF", "ghp_aaa"):
        assert secret not in out
    assert "127.0.0.1" in sanitize("127.0.0.1")


def test_embed_marker_roundtrip():
    msg = E.build_message("rules", {"embeds": [{"title": "x", "description": "see <#faq>"}]}, resolver=lambda n: "42")
    assert "<#42>" in msg["embeds"][0]["description"]
    key, h = E.find_marker(msg)
    assert key == "rules" and len(h) == 12


def test_doxx_patterns():
    from bot.cogs.security import DOXX_PATTERNS
    def hit(t):
        return [n for n, rx in DOXX_PATTERNS.items() if rx.search(t)]
    assert hit("my ip is 84.150.23.7") == ["IP address"]
    assert hit("call +49 151 2345 6789") == ["phone number"]
    assert "Discord token" in hit(".".join(["MTAw" + "MDAw" * 5, "Gab" + "cde", "x" * 38]))
    # common support text must not trigger
    for ok in ("driver 566.36", "Windows 10.0.22631.4460", "release v0.1.0", "192.168.1.5 is my router",
               "1113x626->1920x1080 at 8.3 fps", "127.0.0.1"):
        assert hit(ok) == [], ok
