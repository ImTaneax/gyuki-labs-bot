"""Non-wagering workshop progression, separate from VP and external coins."""
import datetime as dt
import hashlib
import time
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
CREATE TABLE IF NOT EXISTS lab_assets (
 user_id INTEGER NOT NULL, slot TEXT NOT NULL, level INTEGER NOT NULL,
 last_at INTEGER NOT NULL, carry INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(user_id, slot), CHECK(level BETWEEN 1 AND 3), CHECK(carry BETWEEN 0 AND 3599)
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
OFFLINE_HOURS = 168
ASSETS = tuple(
    Gear(f"{slot}-{i}", name, slot, i, price, rate)
    for slot, names, prices, rates in (
        ("node", ("Render Node", "Render Farm", "Gyuki Compute Cluster"), (300, 750, 1800), (15, 60, 160)),
        ("storage", ("Storage Server", "Archive Center", "Gyuki Data Center"), (240, 600, 1440), (12, 42, 122)),
    )
    for i, (name, price, rate) in enumerate(zip(names, prices, rates), 1)
)
ASSET_BY_KEY = {a.key: a for a in ASSETS}
ASSET_RATE = {(a.slot, a.level): a.bonus for a in ASSETS}


def payback_hours(asset):
    """Hours to recover this tier's price from its incremental income."""
    previous = ASSET_RATE.get((asset.slot, asset.level - 1), 0)
    return asset.price / (asset.bonus - previous)


def accrue(asset, now):
    elapsed = max(0, min(now - asset["last_at"], OFFLINE_HOURS * 3600))
    units = elapsed * ASSET_RATE[(asset["slot"], asset["level"])] + asset["carry"]
    amount, carry = divmod(units, 3600)
    return amount, carry, max(now, asset["last_at"])


def day_key():
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def puzzle(uid, day):
    h = hashlib.sha256(f"gyuki-lab-v1:{uid}:{day}".encode()).digest()
    a, step = 2 + h[0] % 19, 2 + h[1] % 9
    return (" · ".join(str(a + step*i) for i in range(4)) + " · ?", a+4*step)


class LabStore:
    def __init__(self, path):
        self.path = path

    async def change(self, uid, fn, *, now=None, asset=None):
        # Independent transaction: no interleaving with shared bot connection.
        async with aiosqlite.connect(self.path, timeout=5) as conn:
            conn.row_factory = aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            await conn.execute("INSERT OR IGNORE INTO lab_players(user_id) VALUES (?)", (uid,))
            async with conn.execute("SELECT * FROM lab_players WHERE user_id=?", (uid,)) as cur:
                row = dict(await cur.fetchone())
            stamp = int(time.time()) if now is None else int(now)
            async with conn.execute("SELECT * FROM lab_assets WHERE user_id=?", (uid,)) as cur:
                assets = {r["slot"]: dict(r) for r in await cur.fetchall()}
            accrued = 0
            for slot, a in assets.items():
                amount, carry, cursor = accrue(a, stamp)
                accrued += amount
                a.update(last_at=cursor, carry=carry)
                await conn.execute("UPDATE lab_assets SET last_at=?, carry=? WHERE user_id=? AND slot=?", (cursor, carry, uid, slot))
            paid = min(CAP - row["credits"], accrued)
            if paid:
                row["credits"] += paid
                row["earned"] += paid
                await conn.execute("UPDATE lab_players SET credits=?, earned=? WHERE user_id=?", (row["credits"], row["earned"], uid))
            if asset is not None:
                old = assets.get(asset.slot)
                level = old["level"] if old else 0
                if level >= asset.level:
                    result, updates = ("Already owned or superseded.", row["credits"]), {}
                elif level != asset.level - 1:
                    result, updates = ("Unlock the previous tier first.", row["credits"]), {}
                elif row["credits"] < asset.price:
                    result, updates = (f"You need {asset.price-row['credits']} more LC.", row["credits"]), {}
                else:
                    cursor = max(stamp, old["last_at"] if old else stamp)
                    carry = old["carry"] if old else 0
                    await conn.execute("INSERT OR REPLACE INTO lab_assets(user_id,slot,level,last_at,carry) VALUES (?,?,?,?,?)", (uid, asset.slot, asset.level, cursor, carry))
                    result, updates = (None, row["credits"]-asset.price), {"credits": row["credits"]-asset.price}
            else:
                result, updates = fn(row)
            if updates:
                if not set(updates) <= set(row) - {"user_id"}:
                    raise ValueError("Invalid Lab field")
                sql = ", ".join(f"{key}=?" for key in updates)
                await conn.execute(f"UPDATE lab_players SET {sql} WHERE user_id=?", (*updates.values(), uid))
            await conn.commit()
            if isinstance(result, dict):
                result = dict(result, assets={s: a["level"] for s, a in assets.items()}, income_hour=sum(ASSET_RATE[(s,a["level"])] for s,a in assets.items()), offline_paid=paid)
            return result

    async def status(self, uid, *, now=None):
        return await self.change(uid, lambda row: (row, {}), now=now)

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

    async def buy(self, uid, key, *, now=None):
        if key in ASSET_BY_KEY:
            return await self.change(uid, lambda row: (None, {}), now=now, asset=ASSET_BY_KEY[key])
        gear = BY_KEY[key]
        def apply(row):
            if row[gear.slot] >= gear.level:
                return ("Already owned or superseded.", row["credits"]), {}
            if row[gear.slot] != gear.level-1:
                return ("Unlock the previous tier first.", row["credits"]), {}
            if row["credits"] < gear.price:
                return (f"You need {gear.price-row['credits']} more LC.", row["credits"]), {}
            return (None, row["credits"]-gear.price), {gear.slot: gear.level, "credits": row["credits"]-gear.price}
        return await self.change(uid, apply, now=now)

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
