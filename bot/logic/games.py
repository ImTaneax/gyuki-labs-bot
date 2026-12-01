"""Minigames without stakes: Tic-Tac-Toe, Connect Four, trivia, coin flip, dice."""
from __future__ import annotations

import random
from dataclasses import dataclass, field


@dataclass
class TicTacToe:
    players: tuple[int, int]
    board: list[int] = field(default_factory=lambda: [0] * 9)   # 0 empty, 1 X, 2 O
    turn: int = 0                                              # index into players
    LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))

    @property
    def current(self) -> int:
        return self.players[self.turn]

    def play(self, user_id: int, cell: int) -> str:
        if self.winner() or self.full():
            return "over"
        if user_id != self.current:
            return "not your turn"
        if not 0 <= cell < 9 or self.board[cell]:
            return "invalid"
        self.board[cell] = self.turn + 1
        self.turn ^= 1
        return "ok"

    def winner(self) -> int | None:
        for a, b, c in self.LINES:
            if self.board[a] and self.board[a] == self.board[b] == self.board[c]:
                return self.players[self.board[a] - 1]
        return None

    def full(self) -> bool:
        return all(self.board)


@dataclass
class ConnectFour:
    players: tuple[int, int]
    rows: int = 6
    cols: int = 7
    grid: list[list[int]] = field(default_factory=list)
    turn: int = 0

    def __post_init__(self):
        if not self.grid:
            self.grid = [[0] * self.cols for _ in range(self.rows)]

    @property
    def current(self) -> int:
        return self.players[self.turn]

    def drop(self, user_id: int, col: int) -> str:
        if self.winner() or self.full():
            return "over"
        if user_id != self.current:
            return "not your turn"
        if not 0 <= col < self.cols or self.grid[0][col]:
            return "invalid"
        for r in range(self.rows - 1, -1, -1):
            if not self.grid[r][col]:
                self.grid[r][col] = self.turn + 1
                break
        self.turn ^= 1
        return "ok"

    def winner(self) -> int | None:
        g, R, C = self.grid, self.rows, self.cols
        for r in range(R):
            for c in range(C):
                p = g[r][c]
                if not p:
                    continue
                for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
                    if all(0 <= r + dr * k < R and 0 <= c + dc * k < C and g[r + dr * k][c + dc * k] == p
                           for k in range(4)):
                        return self.players[p - 1]
        return None

    def full(self) -> bool:
        return all(self.grid[0])

    def render(self) -> str:
        sym = {0: "⚫", 1: "🔴", 2: "⚪"}
        return "\n".join("".join(sym[v] for v in row) for row in self.grid) + "\n" + "".join(
            f"{i + 1}\N{COMBINING ENCLOSING KEYCAP}" for i in range(self.cols))


def coinflip(rng: random.Random | None = None) -> str:
    return (rng or random).choice(["Heads", "Tails"])


def roll_dice(sides: int = 6, count: int = 1, rng: random.Random | None = None) -> list[int]:
    sides, count = max(2, min(sides, 100)), max(1, min(count, 10))
    return [(rng or random).randint(1, sides) for _ in range(count)]


def pick_trivia(questions: list[dict], recent: list[str], rng: random.Random | None = None) -> dict:
    pool = [q for q in questions if q["q"] not in recent] or questions
    return (rng or random).choice(pool)


# ---------------------------------------------------------------- casino (free points only)
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]
SUITS = ["♠", "♥", "♦", "♣"]


def hand_value(cards: list[str]) -> int:
    total, aces = 0, 0
    for c in cards:
        r = c[:-1]
        if r == "A":
            aces += 1
            total += 11
        elif r in ("J", "Q", "K"):
            total += 10
        else:
            total += int(r)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


@dataclass
class Blackjack:
    bet: int
    rng: random.Random = field(default_factory=random.Random)
    deck: list[str] = field(default_factory=list)
    player: list[str] = field(default_factory=list)
    dealer: list[str] = field(default_factory=list)
    finished: bool = False
    result: str = ""

    def __post_init__(self):
        if not self.deck:
            self.deck = [r + s for r in RANKS for s in SUITS]
            self.rng.shuffle(self.deck)
        if not self.player:
            self.player = [self.deck.pop(), self.deck.pop()]
            self.dealer = [self.deck.pop(), self.deck.pop()]
            if hand_value(self.player) == 21:
                self.stand()

    def hit(self) -> None:
        if self.finished:
            return
        self.player.append(self.deck.pop())
        if hand_value(self.player) > 21:
            self.finished, self.result = True, "bust"
        elif hand_value(self.player) == 21:
            self.stand()

    def stand(self) -> None:
        if self.finished:
            return
        while hand_value(self.dealer) < 17:   # dealer stands on all 17s
            self.dealer.append(self.deck.pop())
        p, d = hand_value(self.player), hand_value(self.dealer)
        natural = p == 21 and len(self.player) == 2
        if d > 21 or p > d:
            self.result = "blackjack" if natural and not (d == 21 and len(self.dealer) == 2) else "win"
        elif p == d:
            self.result = "push"
        else:
            self.result = "lose"
        self.finished = True

    def payout(self) -> int:
        """Net change in points."""
        return {"blackjack": self.bet * 3 // 2, "win": self.bet, "push": 0, "lose": -self.bet, "bust": -self.bet}.get(self.result, 0)


RED_NUMBERS = {1, 3, 5, 7, 9, 12, 14, 16, 18, 19, 21, 23, 25, 27, 30, 32, 34, 36}


def roulette_spin(rng: random.Random | None = None) -> int:
    return (rng or random).randint(0, 36)       # European wheel, single zero


def roulette_payout(bet_type: str, number: int | None, result: int, stake: int) -> int:
    """Net change. bet_type: red, black, even, odd, low (1-18), high (19-36), number."""
    if bet_type == "number":
        return stake * 35 if number == result else -stake
    if result == 0:
        return -stake
    wins = {"red": result in RED_NUMBERS, "black": result not in RED_NUMBERS, "even": result % 2 == 0,
            "odd": result % 2 == 1, "low": result <= 18, "high": result >= 19}[bet_type]
    return stake if wins else -stake


SLOT_SYMBOLS = ["🍒", "🍋", "🔔", "⭐", "💎", "7️⃣"]
SLOT_PAYTABLE = {"7️⃣": 20, "💎": 10, "⭐": 6, "🔔": 4, "🍋": 3, "🍒": 2}   # three of a kind multiplier


def slots_spin(rng: random.Random | None = None) -> list[str]:
    r = rng or random
    return [r.choice(SLOT_SYMBOLS) for _ in range(3)]   # every symbol equally likely, no hidden weighting


def slots_payout(reels: list[str], stake: int) -> int:
    if reels[0] == reels[1] == reels[2]:
        return stake * SLOT_PAYTABLE[reels[0]]
    if len(set(reels)) == 2:
        return 0                                        # a pair returns the stake
    return -stake
