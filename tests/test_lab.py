import asyncio
from bot.db import DB
from bot.logic.lab import GEAR, JOB_LIMIT, LabStore, puzzle

DAY = "2026-12-03"


async def setup(path):
    db = DB(path)
    await db.open()
    await db.close()
    return LabStore(path)


def test_progression_and_daily_caps(tmp_path):
    async def scenario():
        s = await setup(tmp_path / "test.sqlite")
        assert len(GEAR) == 9
        assert (await s.buy(1, "gpu-2"))[0] == "Unlock the previous tier first."
        jobs = await asyncio.gather(*(s.work(1, "render", DAY) for _ in range(10)))
        assert sum(x[0] for x in jobs) == 300
        assert (await s.status(1))["jobs"] == JOB_LIMIT
        results = await asyncio.gather(*(s.buy(1, "gpu-1") for _ in range(5)))
        assert sum(error is None for error, _ in results) == 1
        assert (await s.status(1))["credits"] == 0
        assert (await s.work(1, "render", "2026-12-04"))[0] == 115
        assert (await s.work(1, "compile", "2026-12-04"))[0] == 100
        assert (await s.status(1))["earned"] == 515
    asyncio.run(scenario())


def test_puzzle_concurrent_and_privacy(tmp_path):
    async def scenario():
        path = tmp_path / "test.sqlite"
        s = await setup(path)
        _, expected = puzzle(2, DAY)
        results = await asyncio.gather(*(s.answer(2, expected, DAY) for _ in range(8)))
        assert sum(amount for _, amount in results) == 150
        assert (await s.status(2))["credits"] == 150
        for _ in range(3):
            assert (await s.answer(3, -1, DAY))[0] == "wrong"
        assert (await s.answer(3, puzzle(3, DAY)[1], DAY))[0] == "limit"
        db = DB(path)
        await db.open()
        assert (await db.user(2))["points"] == 0
        await db.delete_user_data(2)
        assert not await db.one("SELECT * FROM lab_players WHERE user_id=?", 2)
        await db.close()
    asyncio.run(scenario())
