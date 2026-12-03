import datetime as dt
import sqlite3
from contextlib import closing
from bot.logic.backup import snapshot

def test_local_snapshot_wal_restore_and_rotation(tmp_path):
    p = tmp_path / "live.sqlite3"
    with closing(sqlite3.connect(p)) as live:
        live.execute("PRAGMA journal_mode=WAL")
        live.execute("CREATE TABLE example(value TEXT)")
        live.execute("INSERT INTO example VALUES ('synthetic')")
        live.commit()
        day = dt.date(2026,12,1)
        assert snapshot(p, day) == "New snapshot verified"
        backup = p.parent / "local-backups" / "gyuki-2026-12-01.sqlite3"
        with closing(sqlite3.connect(backup)) as restored:
            assert restored.execute("SELECT value FROM example").fetchone() == ("synthetic",)
        assert snapshot(p, day) == "Verified daily snapshot already exists"
        assert backup.stat().st_mode & 0o777 == 0o600
        for offset in range(1,9):
            snapshot(p, day+dt.timedelta(days=offset))
        assert len(list(backup.parent.glob("gyuki-*.sqlite3"))) == 7
        assert not backup.exists()
