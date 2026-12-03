import asyncio
from bot.db import DB
from bot.logic.lab import LabStore, ASSETS, OFFLINE_HOURS, CAP, accrue

def test_accrual_bounds():
    asset = {"slot":"node","level":1,"last_at":100,"carry":0}
    assert accrue(asset, 99) == (0,0,100)
    assert accrue(asset, 1300) == (1,0,1300)
    assert accrue(asset, 100+3600*1000)[0] == 3*OFFLINE_HOURS

def test_offline_assets_concurrent_restart_upgrade_delete(tmp_path):
    async def scenario():
        path = tmp_path / "live.sqlite"
        db = DB(path)
        await db.open()
        await db.run("INSERT INTO lab_players(user_id,credits) VALUES (?,?)", 1, 10000)
        s = LabStore(path)
        assert len(ASSETS) == 6
        assert (await s.buy(1,"node-2",now=100))[0] is not None
        results = await asyncio.gather(*(s.buy(1,"node-1",now=100) for _ in range(5)))
        assert sum(err is None for err,_ in results) == 1
        assert (await s.status(1,now=100))["credits"] == 9400
        await db.close()
        db = DB(path)
        await db.open()
        s = LabStore(path)
        claims = await asyncio.gather(*(s.status(1,now=3700) for _ in range(6)))
        assert sum(x["offline_paid"] for x in claims) == 3
        assert (await s.buy(1,"node-2",now=7300))[0] is None
        result = await s.status(1,now=10900)
        assert result["offline_paid"] == 7
        assert result["credits"] == 9400+3+3-1800+7
        assert (await s.status(1,now=100))["offline_paid"] == 0
        assert (await s.status(1,now=10900+999*3600))["offline_paid"] == 7*OFFLINE_HOURS
        await db.run("UPDATE lab_players SET credits=? WHERE user_id=?",CAP,1)
        assert (await s.status(1,now=10900+1000*3600))["offline_paid"] == 0
        await db.delete_user_data(1)
        assert await db.one("SELECT * FROM lab_assets WHERE user_id=?",1) is None
        await db.close()
    asyncio.run(scenario())
