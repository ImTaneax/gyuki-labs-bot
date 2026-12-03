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
