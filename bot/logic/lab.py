"""Non-wagering workshop progression, separate from VP and external coins."""
import datetime as dt
import hashlib
from dataclasses import dataclass
import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS lab_players (
 user_id INTEGER PRIMARY KEY, credits INTEGER NOT NULL DEFAULT 0 CHECK(credits>=0),
 earned INTEGER NOT NULL DEFAULT 0, work_day TEXT NOT NULL DEFAULT '',
 jobs INTEGER NOT NULL DEFAULT 0, puzzle_day TEXT NOT NULL DEFAULT '',
 attempts INTEGER NOT NULL DEFAULT 0, solved INTEGER NOT NULL DEFAULT 0,
 gpu INTEGER NOT NULL DEFAULT 0, cpu INTEGER NOT NULL DEFAULT 0, ssd INTEGER NOT NULL DEFAULT 0
);
"""
CAP = 1_000_000
JOB_LIMIT = 3
PUZZLE_LIMIT = 3
JOBS = {"render": ("gpu", "Render scene"), "compile": ("cpu", "Compile build"),
        "archive": ("ssd", "Archive research")}


@dataclass(frozen=True)
class Gear:
    key: str
    name: str
    slot: str
    level: int
    price: int
    bonus: int


GEAR = tuple(
    Gear(f"{slot}-{i}", name, slot, i, price, bonus)
    for slot, names in (
        ("gpu", ("Render GPU", "Performance GPU", "Gyuki GPU")),
        ("cpu", ("Dev CPU", "Compiler CPU", "Gyuki CPU")),
        ("ssd", ("Research SSD", "Archive SSD", "Gyuki SSD")),
    )
    for i, (name, price, bonus) in enumerate(zip(names, (300, 900, 2400), (15, 35, 60)), 1)
)
BY_KEY = {g.key: g for g in GEAR}


def day_key():
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def puzzle(uid, day):
    h = hashlib.sha256(f"gyuki-lab-v1:{uid}:{day}".encode()).digest()
    a, step = 2 + h[0] % 19, 2 + h[1] % 9
    return (" · ".join(str(a + step*i) for i in range(4)) + " · ?", a+4*step)


class LabStore:
    def __init__(self, path):
        self.path = path

    async def change(self, uid, fn):
        # Independent transaction: no interleaving with shared bot connection.
        async with aiosqlite.connect(self.path, timeout=5) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            await conn.execute("INSERT OR IGNORE INTO lab_players(user_id) VALUES (?)", (uid,))
            async with conn.execute("SELECT * FROM lab_players WHERE user_id=?", (uid,)) as cur:
                row = dict(await cur.fetchone())
            result, updates = fn(row)
            if updates:
                if not set(updates) <= set(row) - {"user_id"}:
                    raise ValueError("Invalid Lab field")
                sql = ", ".join(f"{key}=?" for key in updates)
                await conn.execute(f"UPDATE lab_players SET {sql} WHERE user_id=?", (*updates.values(), uid))
            await conn.commit()
            return result

    async def status(self, uid):
        return await self.change(uid, lambda row: (row, {}))

    async def work(self, uid, task, day):
        slot, _ = JOBS[task]
        def apply(row):
            count = row["jobs"] if row["work_day"] == day else 0
            if count >= JOB_LIMIT or row["credits"] >= CAP:
                return (0, row["credits"], count), {}
            amount = min(CAP-row["credits"], 100 + (0, 15, 35, 60)[row[slot]])
            return (amount, row["credits"]+amount, count+1), {
                "credits": row["credits"]+amount, "earned": row["earned"]+amount,
                "work_day": day, "jobs": count+1,
            }
        return await self.change(uid, apply)

    async def buy(self, uid, key):
        gear = BY_KEY[key]
        def apply(row):
            if row[gear.slot] >= gear.level:
                return ("Already owned or superseded.", row["credits"]), {}
            if row[gear.slot] != gear.level-1:
                return ("Unlock the previous tier first.", row["credits"]), {}
            if row["credits"] < gear.price:
                return (f"You need {gear.price-row['credits']} more LC.", row["credits"]), {}
            return (None, row["credits"]-gear.price), {gear.slot: gear.level, "credits": row["credits"]-gear.price}
        return await self.change(uid, apply)

    async def answer(self, uid, answer, day):
        _, expected = puzzle(uid, day)
        def apply(row):
            same = row["puzzle_day"] == day
            attempts = row["attempts"] if same else 0
            if same and row["solved"]:
                return ("already", 0), {}
            if attempts >= PUZZLE_LIMIT:
                return ("limit", 0), {}
            correct = answer == expected
            amount = min(CAP-row["credits"], 150) if correct else 0
            return ("correct" if correct else "wrong", amount), {
                "puzzle_day": day, "attempts": attempts+1, "solved": int(correct),
                "credits": row["credits"]+amount, "earned": row["earned"]+amount,
            }
        return await self.change(uid, apply)

    async def leaderboard(self):
        async with aiosqlite.connect(self.path, timeout=5) as conn:
            async with conn.execute("SELECT user_id, earned FROM lab_players WHERE earned>0 ORDER BY earned DESC, user_id LIMIT 10") as cur:
                return await cur.fetchall()
