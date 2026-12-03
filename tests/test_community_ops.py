import datetime as dt
import pytest
from bot.logic.community_ops import achievements,event_window,week_start,public_commit,coverage

def test_public_source_only():
    sha="a"*40
    assert "ImTaneax/gyuki-labs-bot/commit/" in public_commit("ImTaneax/gyuki-labs-bot",{"sha":sha})
    with pytest.raises(ValueError):
        public_commit("ImTaneax/gyuki-labs-launcher",{"sha":sha})
    with pytest.raises(ValueError):
        public_commit("ImTaneax/gyuki-labs-bot",{"sha":"invalid"})

def test_time_and_milestones():
    now=dt.datetime(2026,12,3,12,tzinfo=dt.timezone.utc)
    assert week_start(now)=="2026-11-30"
    assert event_window(now+dt.timedelta(minutes=59),now)
    assert not event_window(now+dt.timedelta(hours=2),now)
    assert not event_window(now,now)
    assert achievements(10,1,0)[1]==("Active Member",10,10)
    assert coverage([{"verification":"dev_verified"},{"verification":"not_comparable"}])=={"dev_verified":1,"reproduced":0,"self_reported":0,"not_comparable":1}

def test_votes_unique_and_erasure(tmp_path):
    import asyncio
    from bot.db import DB
    async def scenario():
        db=DB(tmp_path/"votes.sqlite")
        await db.open()
        try:
            await asyncio.gather(*(db.run("INSERT OR REPLACE INTO suggestion_votes VALUES (?,?,?)",7,1,"yes") for _ in range(10)))
            assert (await db.one("SELECT COUNT(*) AS n FROM suggestion_votes"))["n"]==1
            await db.run("INSERT OR REPLACE INTO suggestion_votes VALUES (?,?,?)",7,1,"no")
            assert (await db.one("SELECT vote FROM suggestion_votes"))["vote"]=="no"
            await db.delete_user_data(1)
            assert (await db.one("SELECT COUNT(*) AS n FROM suggestion_votes"))["n"]==0
        finally:
            await db.close()
    asyncio.run(scenario())

def test_dashboard_updates_without_duplicate():
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from bot.cogs.community_ops import CommunityOps
    from bot.app import embed
    async def scenario():
        cog=object.__new__(CommunityOps)
        cog.bot=SimpleNamespace(user=SimpleNamespace(id=1))
        cog._lock=asyncio.Lock()
        old=embed("Old")
        old.set_footer(text="Gyuki Labs | live-dashboard-test-v1")
        msg=SimpleNamespace(id=7,author=SimpleNamespace(id=1),embeds=[old],edit=AsyncMock())
        ch=SimpleNamespace(fetch_message=AsyncMock(return_value=msg),send=AsyncMock())
        cog.channel=lambda key:ch
        cog.get_state=AsyncMock(return_value=7)
        cog.put_state=AsyncMock()
        await cog.dashboard("test",embed("New"))
        msg.edit.assert_awaited_once()
        ch.send.assert_not_awaited()
        cog.put_state.assert_awaited_once_with("dashboard:test",7)
    asyncio.run(scenario())
