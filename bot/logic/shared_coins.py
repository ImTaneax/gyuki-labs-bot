"""Shared vendor wallet; local records are migration and payout journals, not money."""
import datetime as dt
import os
import time
import uuid
import aiosqlite
import httpx
from .lab import GEAR, ASSETS, JOBS, JOB_LIMIT, PUZZLE_LIMIT, puzzle, accrue

CATALOG=(*GEAR,*ASSETS)
SCHEMA="""
CREATE TABLE IF NOT EXISTS coin_journal(
 id TEXT PRIMARY KEY, uid INTEGER NOT NULL, kind TEXT NOT NULL,
 amount INTEGER NOT NULL CHECK(amount>0), status TEXT NOT NULL, created INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS coin_journal_uid ON coin_journal(uid,status);
CREATE TABLE IF NOT EXISTS coin_migrations(uid INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS coin_legacy_assets(uid INTEGER, slot TEXT, level INTEGER, PRIMARY KEY(uid,slot));
CREATE TABLE IF NOT EXISTS coin_reward_limits(uid INTEGER, day TEXT, count INTEGER,
 PRIMARY KEY(uid,day));
"""

class CoinUnavailable(Exception):
    pass

class Vendor:
    def __init__(self,guild,token=None,transport=None):
        self.guild=int(guild)
        self.token=token if token is not None else os.getenv("UNBELIEVABOAT_API_TOKEN")
        self.transport=transport

    async def request(self,method,path,**kwargs):
        if not self.token:
            raise CoinUnavailable("Shared economy connection is not configured.")
        try:
            async with httpx.AsyncClient(base_url="https://unbelievaboat.com/api/v1/",headers={"Authorization":self.token},timeout=8,follow_redirects=False,transport=self.transport) as client:
                response=await client.request(method,f"guilds/{self.guild}/{path}",**kwargs)
                response.raise_for_status()
                result=response.json()
                if not isinstance(result,dict):
                    raise ValueError()
                return result
        except (httpx.HTTPError,ValueError):
            raise CoinUnavailable("Shared economy request could not be verified.") from None

    async def payout(self,uid,amount,ref):
        result=await self.request("PATCH",f"users/{int(uid)}",json={"cash":amount,"reason":f"Gyuki workshop {ref}"})
        cash = result.get("cash")
        if str(result.get("user_id"))!=str(uid) or isinstance(cash,bool) or not (isinstance(cash,int) or isinstance(cash,str) and cash.lstrip("-").isdigit()):
            raise CoinUnavailable("Payout response could not be verified.")

    async def list_items(self,path):
        items=[]
        for page in range(1,11):
            data=await self.request("GET",path,params={"page":page,"limit":100})
            if not isinstance(data.get("items"),list) or not isinstance(data.get("total_pages"),int):
                raise CoinUnavailable("Invalid inventory response.")
            items.extend(data["items"])
            if page>=data["total_pages"]:
                return items
        raise CoinUnavailable("Inventory exceeds pagination limit.")

    async def catalog(self):
        items=await self.list_items("items")
        catalog={}
        for gear in CATALOG:
            matches=[i for i in items if i.get("name")==gear.name]
            if len(matches)!=1:
                raise CoinUnavailable("Shared hardware catalog is not ready.")
            item=matches[0]
            if str(item.get("price"))!=str(gear.price) or item.get("is_inventory") is not True or item.get("is_sellable") is not False or item.get("max_quantity")!=1 or item.get("is_usable") is not False or item.get("actions") or item.get("outcome_pools"):
                raise CoinUnavailable("Shared hardware catalog configuration mismatch.")
            catalog[str(item["id"])]=gear
        return catalog

    async def owned(self,uid):
        catalog=await self.catalog()
        inv=await self.list_items(f"users/{int(uid)}/inventory")
        levels={}
        for item in inv:
            gear=catalog.get(str(item.get("item_id")))
            if gear and isinstance(item.get("quantity"),int) and item["quantity"]>0:
                levels[gear.slot]=max(levels.get(gear.slot,0),gear.level)
        return levels

class SharedCoins:
    def __init__(self,path,vendor):
        self.path,self.vendor=path,vendor

    async def action(self,uid,kind,value=None,*,stamp=None):
        if not self.vendor.token:
            raise CoinUnavailable("Shared economy is not connected. Existing balances are preserved.")
        stamp=int(time.time()) if stamp is None else int(stamp)
        day=dt.datetime.fromtimestamp(stamp,dt.timezone.utc).date().isoformat()
        owned=await self.vendor.owned(uid) if kind in {"work","collect","inventory"} else {}
        if kind != "migrate":
            await self.action(uid,"migrate",stamp=stamp)
        start=int(dt.datetime.fromtimestamp(stamp,dt.timezone.utc).replace(hour=0,minute=0,second=0,microsecond=0).timestamp())
        async with aiosqlite.connect(self.path,timeout=5) as conn:
            conn.row_factory=aiosqlite.Row
            await conn.execute("BEGIN IMMEDIATE")
            async def one(sql,*args):
                async with conn.execute(sql,args) as cur:
                    return await cur.fetchone()
            if await one("SELECT 1 FROM coin_journal WHERE uid=? AND status='pending'",uid):
                raise CoinUnavailable("Previous payout needs staff reconciliation; no automatic duplicate payment.")
            await conn.execute("INSERT OR IGNORE INTO lab_players(user_id) VALUES (?)",(uid,))
            row=dict(await one("SELECT * FROM lab_players WHERE user_id=?",uid))
            migrated=await one("SELECT 1 FROM coin_migrations WHERE uid=?",uid)
            amount=0
            message=""
            if kind=="migrate":
                if migrated:
                    return "Old balances already migrated.",0
                vp=await one("SELECT points FROM users WHERE user_id=?",uid)
                amount=max(0,row["credits"])+max(0,vp["points"] if vp else 0)
                await conn.execute("INSERT OR IGNORE INTO coin_legacy_assets SELECT user_id,slot,level FROM lab_assets WHERE user_id=?", (uid,))
                if amount==0:
                    await conn.execute("INSERT INTO coin_migrations VALUES (?)",(uid,))
                    await conn.commit()
                    return "No old balance to migrate.",0
                message="Legacy balances transferred"
            elif not migrated:
                raise CoinUnavailable("Run /lab migrate once to transfer any old balance first.")
            elif kind=="work":
                slot,_=JOBS[value]
                count=row["jobs"] if row["work_day"]==day else 0
                paid_today=await one("SELECT COUNT(*) AS n FROM coin_journal WHERE uid=? AND kind='work' AND created>=? AND created<?",uid,start,start+86400)
                if count>=JOB_LIMIT or paid_today["n"]>=JOB_LIMIT:
                    return "Daily job limit reached.",0
                amount=100+(0,15,35,60)[max(row[slot],owned.get(slot,0))]
                await conn.execute("UPDATE lab_players SET work_day=?,jobs=? WHERE user_id=?",(day,count+1,uid))
                message="Workshop job"
            elif kind=="puzzle":
                same=row["puzzle_day"]==day
                count=row["attempts"] if same else 0
                paid_today=await one("SELECT 1 FROM coin_journal WHERE uid=? AND kind='puzzle' AND created>=? AND created<?",uid,start,start+86400)
                if paid_today or (same and row["solved"]) or count>=PUZZLE_LIMIT:
                    return "Puzzle completed or attempt limit reached.",0
                correct=value==puzzle(uid,day)[1]
                await conn.execute("UPDATE lab_players SET puzzle_day=?,attempts=?,solved=? WHERE user_id=?",(day,count+1,int(correct),uid))
                amount=150 if correct else 0
                message="Correct puzzle" if correct else "Incorrect answer"
            elif kind in {"collect","inventory"}:
                for slot in ("node","storage"):
                    old=await one("SELECT * FROM lab_assets WHERE user_id=? AND slot=?",uid,slot)
                    legacy=await one("SELECT level FROM coin_legacy_assets WHERE uid=? AND slot=?",uid,slot)
                    level=max(legacy["level"] if legacy else 0,owned.get(slot,0))
                    if not level:
                        await conn.execute("DELETE FROM lab_assets WHERE user_id=? AND slot=?",(uid,slot))
                        continue
                    if old and level < old["level"]:
                        await conn.execute("UPDATE lab_assets SET level=?,last_at=?,carry=0 WHERE user_id=? AND slot=?",(level,max(stamp,old["last_at"]),uid,slot))
                        continue
                    if old:
                        if kind=="inventory":
                            continue
                        earned,carry,cursor=accrue(dict(old),stamp)
                        amount+=earned
                    else:
                        carry,cursor=0,stamp
                    await conn.execute("INSERT OR REPLACE INTO lab_assets VALUES (?,?,?,?,?)",(uid,slot,level,cursor,carry))
                message="Offline earnings" if kind=="collect" else "Inventory synchronized; use /lab collect to settle existing assets"
            elif kind=="reward":
                count=await one("SELECT count FROM coin_reward_limits WHERE uid=? AND day=?",uid,day)
                n=count["count"] if count else 0
                paid_today=await one("SELECT COUNT(*) AS n FROM coin_journal WHERE uid=? AND kind='reward' AND created>=? AND created<?",uid,start,start+86400)
                if n>=3 or paid_today["n"]>=3:
                    return "Daily minigame reward limit reached.",0
                amount=20
                await conn.execute("INSERT OR REPLACE INTO coin_reward_limits VALUES (?,?,?)",(uid,day,n+1))
                message="Skill game reward"
            else:
                raise ValueError("Unknown action")
            if not amount:
                await conn.commit()
                return message,0
            ref=uuid.uuid4().hex
            await conn.execute("INSERT INTO coin_journal VALUES (?,?,?,?,?,?)",(ref,uid,kind,amount,"pending",stamp))
            await conn.commit()
        # Commit before the non-idempotent PATCH. Never retry an uncertain payout.
        await self.vendor.payout(uid,amount,ref)
        async with aiosqlite.connect(self.path,timeout=5) as conn:
            await conn.execute("BEGIN IMMEDIATE")
            if kind=="migrate":
                await conn.execute("UPDATE users SET points=0 WHERE user_id=?",(uid,))
                await conn.execute("UPDATE lab_players SET credits=0 WHERE user_id=?",(uid,))
                await conn.execute("INSERT INTO coin_migrations VALUES (?)",(uid,))
            else:
                await conn.execute("UPDATE lab_players SET earned=earned+? WHERE user_id=?",(amount,uid))
            await conn.execute("UPDATE coin_journal SET status='confirmed' WHERE id=? AND status='pending'",(ref,))
            await conn.commit()
        return message,amount
