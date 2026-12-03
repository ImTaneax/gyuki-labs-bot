import asyncio
from bot.db import DB
from bot.logic.lab import LabStore, ASSETS, OFFLINE_HOURS, CAP, accrue, payback_hours

def test_accrual_bounds():
    asset = {"slot":"node","level":1,"last_at":100,"carry":0}
    assert accrue(asset, 99) == (0,0,100)
    assert accrue(asset, 340) == (1,0,340)
    assert accrue(asset, 100+3600*1000)[0] == 15*OFFLINE_HOURS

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
        assert (await s.status(1,now=100))["credits"] == 9700
        await db.close()
        db = DB(path)
        await db.open()
        s = LabStore(path)
        claims = await asyncio.gather(*(s.status(1,now=3700) for _ in range(6)))
        assert sum(x["offline_paid"] for x in claims) == 15
        assert (await s.buy(1,"node-2",now=7300))[0] is None
        result = await s.status(1,now=10900)
        assert result["offline_paid"] == 60
        assert result["credits"] == 9700+15+15-750+60
        assert (await s.status(1,now=100))["offline_paid"] == 0
        assert (await s.status(1,now=10900+999*3600))["offline_paid"] == 60*OFFLINE_HOURS
        await db.run("UPDATE lab_players SET credits=? WHERE user_id=?",CAP,1)
        assert (await s.status(1,now=10900+1000*3600))["offline_paid"] == 0
        await db.delete_user_data(1)
        assert await db.one("SELECT * FROM lab_assets WHERE user_id=?",1) is None
        await db.close()
    asyncio.run(scenario())


def test_rebalanced_catalog_payback_and_maximum():
    assert all(12 <= payback_hours(asset) <= 24 for asset in ASSETS)
    assert sum(asset.bonus for asset in ASSETS if asset.level == 3) == 282
    assert sum(asset.price for asset in ASSETS) == 5130
    assert 282 * OFFLINE_HOURS == 47376


def test_both_income_lines_and_fractional_claims(tmp_path):
    async def scenario():
        path = tmp_path / "both.sqlite"
        db = DB(path)
        await db.open()
        await db.run("INSERT INTO lab_players(user_id,credits) VALUES (?,?)", 1, 10000)
        s = LabStore(path)
        for asset in ASSETS:
            assert (await s.buy(1, asset.key, now=100))[0] is None
        row = await s.status(1, now=100)
        assert row["credits"] == 4870
        assert row["income_hour"] == 282
        assert (await s.status(1, now=110))["offline_paid"] == 0
        assert (await s.status(1, now=3700))["offline_paid"] == 282
        assert (await s.status(1, now=3700))["offline_paid"] == 0
        assert (await s.status(1, now=3700+999*3600))["offline_paid"] == 47376
        await db.close()
    asyncio.run(scenario())
