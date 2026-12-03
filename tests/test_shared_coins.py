import asyncio
import httpx
from bot.db import DB
from bot.logic.shared_coins import Vendor,SharedCoins,CoinUnavailable

def test_migration_single_payout_and_no_retry(tmp_path):
    async def scenario():
        db=DB(tmp_path/"db.sqlite")
        await db.open()
        await db.run("INSERT INTO users(user_id,points) VALUES (?,?)",1,100)
        await db.run("INSERT INTO lab_players(user_id,credits) VALUES (?,?)",1,200)
        calls=[]
        async def handler(req):
            calls.append(req.method)
            return httpx.Response(200,json={"user_id":"1","cash":300})
        s=SharedCoins(db.path,Vendor(123,"synthetic",httpx.MockTransport(handler)))
        assert (await s.action(1,"migrate"))[1]==300
        assert (await s.action(1,"migrate"))[1]==0
        assert calls==["PATCH"]
        assert (await db.user(1))["points"]==0
        await db.run("INSERT INTO users(user_id,points) VALUES (?,?)",2,100)
        async def broken(req):
            calls.append(req.method)
            raise httpx.ReadTimeout("uncertain",request=req)
        s=SharedCoins(db.path,Vendor(123,"synthetic",httpx.MockTransport(broken)))
        for _ in range(2):
            try:
                await s.action(2,"migrate")
                assert False
            except CoinUnavailable:
                pass
        assert calls==["PATCH","PATCH"]
        assert (await db.user(2))["points"]==100
        assert (await db.one("SELECT status FROM coin_journal WHERE uid=?",2))["status"]=="pending"
        await db.close()
    asyncio.run(scenario())


def test_automatic_migration_and_reward_cap_survive_profile_deletion(tmp_path):
    async def scenario():
        db=DB(tmp_path/"reward.sqlite")
        await db.open()
        calls=[]
        async def handler(req):
            calls.append(req.method)
            return httpx.Response(200,json={"user_id":"1","cash":100})
        s=SharedCoins(db.path,Vendor(123,"synthetic",httpx.MockTransport(handler)))
        for _ in range(3):
            assert (await s.action(1,"reward",stamp=100))[1]==20
        await db.delete_user_data(1)
        assert (await s.action(1,"reward",stamp=100))[1]==0
        assert calls==["PATCH"]*3
        await db.close()
    asyncio.run(scenario())


def test_vendor_catalog_and_numeric_string_balance():
    from bot.logic.shared_coins import CATALOG
    async def scenario():
        items=[{"id":str(n),"name":g.name,"price":str(g.price),"is_inventory":True,"is_usable":False,"is_sellable":False,"max_quantity":1,"actions":[],"outcome_pools":[]} for n,g in enumerate(CATALOG,1)]
        async def handler(req):
            if req.method=="PATCH":
                return httpx.Response(200,json={"user_id":"1","cash":"300"})
            if req.url.path.endswith("/inventory"):
                return httpx.Response(200,json={"items":[{"item_id":"1","quantity":1}],"total_pages":1})
            return httpx.Response(200,json={"items":items,"total_pages":1})
        vendor=Vendor(123,"synthetic",httpx.MockTransport(handler))
        assert len(await vendor.catalog())==15
        assert await vendor.owned(1)=={"gpu":1}
        await vendor.payout(1,10,"test")
    asyncio.run(scenario())
