"""SQLite storage (aiosqlite). Stores only what features need: Discord user ids,
levels/points, tickets, bug reports, benchmark results. See docs/PRIVACY.md."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import aiosqlite

from .logic.lab import SCHEMA as LAB_SCHEMA
from .logic.shared_coins import SCHEMA as COIN_SCHEMA

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS users (
  user_id INTEGER PRIMARY KEY,
  xp INTEGER NOT NULL DEFAULT 0,
  points INTEGER NOT NULL DEFAULT 0,
  xp_day TEXT, xp_today INTEGER NOT NULL DEFAULT 0,
  last_daily TEXT, streak INTEGER NOT NULL DEFAULT 0,
  badges TEXT NOT NULL DEFAULT '[]'
);
CREATE TABLE IF NOT EXISTS thanks (giver INTEGER, receiver INTEGER, day TEXT, PRIMARY KEY (giver, receiver, day));
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, thread_id INTEGER UNIQUE,
  category TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', claimed_by INTEGER,
  opened_at TEXT NOT NULL, closed_at TEXT
);
CREATE TABLE IF NOT EXISTS bugreports (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, thread_id INTEGER UNIQUE,
  title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS benchmarks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
  gpu TEXT, vram_gb REAL, cpu TEXT, ram_gb REAL, release TEXT,
  avg_fps REAL, low1_fps REAL, resolution TEXT, settings TEXT, framegen INTEGER, upscaler TEXT,
  scenario TEXT, stability TEXT, issues TEXT, ram_used_gb REAL, vram_used_gb REAL,
  verification TEXT NOT NULL DEFAULT 'self_reported', created_at TEXT NOT NULL, thread_id INTEGER
);
CREATE TABLE IF NOT EXISTS tester_apps (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, message_id INTEGER,
  status TEXT NOT NULL DEFAULT 'pending', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS starboard (message_id INTEGER PRIMARY KEY, board_message_id INTEGER);
CREATE TABLE IF NOT EXISTS cases (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL, rule TEXT NOT NULL, reason TEXT, evidence TEXT,
  action TEXT, system TEXT, status TEXT NOT NULL DEFAULT 'open', created_at TEXT NOT NULL,
  appeal_text TEXT, appeal_message_id INTEGER, reviewed_by INTEGER, reviewed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_cases_user ON cases(user_id, created_at);
CREATE TABLE IF NOT EXISTS suggestion_votes (message_id INTEGER, user_id INTEGER, vote TEXT NOT NULL CHECK(vote IN ('yes','no')), PRIMARY KEY(message_id,user_id));
CREATE TABLE IF NOT EXISTS feed_state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_bench_gpu ON benchmarks(gpu);
"""


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


class DB:
    def __init__(self, path: Path):
        self.path = path
        self.conn: aiosqlite.Connection | None = None

    async def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = await aiosqlite.connect(self.path)
        self.conn.row_factory = aiosqlite.Row
        await self.conn.executescript(SCHEMA + LAB_SCHEMA + COIN_SCHEMA)
        await self.conn.commit()

    async def close(self) -> None:
        if self.conn:
            await self.conn.close()

    async def one(self, sql: str, *args) -> dict | None:
        async with self.conn.execute(sql, args) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None

    async def all(self, sql: str, *args) -> list[dict]:
        async with self.conn.execute(sql, args) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def run(self, sql: str, *args) -> int:
        cur = await self.conn.execute(sql, args)
        await self.conn.commit()
        return cur.lastrowid

    # ---------------------------------------------------------------- users
    async def user(self, uid: int) -> dict:
        await self.conn.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)", (uid,))
        await self.conn.commit()
        row = await self.one("SELECT * FROM users WHERE user_id=?", uid)
        row["badges"] = json.loads(row["badges"])
        return row

    async def update_user(self, uid: int, **fields: Any) -> None:
        allowed = {"xp", "points", "xp_day", "xp_today", "last_daily", "streak", "badges"}
        if not fields or not set(fields) <= allowed:
            raise ValueError("Invalid user update fields")
        if "badges" in fields:
            fields["badges"] = json.dumps(sorted(set(fields["badges"])))
        cols = ", ".join(f"{k}=?" for k in fields)
        await self.run(f"UPDATE users SET {cols} WHERE user_id=?", *fields.values(), uid)

    async def grant_xp(self, uid: int, amount: int, day: str, daily_cap: int | None = None) -> int:
        """Atomic XP increment; a message cap is applied inside the SQL statement."""
        if amount <= 0 or (daily_cap is not None and daily_cap < 0):
            raise ValueError("Invalid XP grant")
        await self.conn.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)", (uid,))
        # A CTE is avoided here: all right-hand sides read the old row in SQLite.
        gained = "(CASE WHEN xp_day=? THEN xp_today ELSE 0 END)"
        delta = "?" if daily_cap is None else f"min(?, max(0, ? - {gained}))"
        dargs = (amount,) if daily_cap is None else (amount, daily_cap, day)
        sql = f"UPDATE users SET xp=xp+{delta}, xp_today={gained}+{delta}, xp_day=? WHERE user_id=?"
        async with self.conn.execute(sql, (*dargs, day, *dargs, day, uid)):
            pass
        await self.conn.commit()
        row = await self.one("SELECT xp FROM users WHERE user_id=?", uid)
        return int(row["xp"])

    async def record_thanks(self, giver: int, receiver: int, day: str) -> bool:
        """Unique insert avoids racing duplicate thanks requests."""
        async with self.conn.execute("INSERT OR IGNORE INTO thanks VALUES (?,?,?)", (giver, receiver, day)) as cur:
            inserted = cur.rowcount == 1
        await self.conn.commit()
        return inserted

    async def leaderboard(self, column: str, limit: int = 10) -> list[dict]:
        if column not in ("xp", "points"):
            raise ValueError(column)
        return await self.all(f"SELECT user_id, {column} FROM users WHERE {column} > 0 ORDER BY {column} DESC LIMIT ?", limit)

    async def delete_user_data(self, uid: int) -> None:
        """Right to erasure: remove a member's stored data (benchmarks are anonymised)."""
        if await self.one("SELECT 1 FROM coin_journal WHERE uid=? AND status='pending'", uid):
            raise ValueError("Unresolved shared coin transaction; contact staff")
        await self.conn.execute("DELETE FROM suggestion_votes WHERE user_id=?", (uid,))
        await self.conn.execute("DELETE FROM coin_reward_limits WHERE uid=?", (uid,))
        await self.conn.execute("DELETE FROM lab_assets WHERE user_id=?", (uid,))
        await self.conn.execute("DELETE FROM lab_players WHERE user_id=?", (uid,))
        await self.conn.execute("DELETE FROM users WHERE user_id=?", (uid,))
        await self.conn.execute("DELETE FROM thanks WHERE giver=? OR receiver=?", (uid, uid))
        await self.conn.execute("UPDATE benchmarks SET user_id=0 WHERE user_id=?", (uid,))
        await self.conn.execute("DELETE FROM tester_apps WHERE user_id=?", (uid,))
        await self.conn.commit()
