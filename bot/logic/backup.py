"""Bounded local SQLite snapshots. Never uploads member data."""
import datetime as dt
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path
from contextlib import closing

MAX_BYTES = 64 * 1024 * 1024
MAX_SNAPSHOTS = 7
NAME = re.compile(r"gyuki-\d{4}-\d{2}-\d{2}\.sqlite3")


def snapshot(source, day=None):
    source = Path(source)
    if not source.is_file() or source.is_symlink():
        raise ValueError("Database missing or unsafe")
    day = day or dt.datetime.now(dt.timezone.utc).date()
    directory = source.parent / "local-backups"
    directory.mkdir(mode=0o700, exist_ok=True)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Unsafe backup directory")
    os.chmod(directory, 0o700)
    target = directory / f"gyuki-{day.isoformat()}.sqlite3"
    if target.exists() or target.is_symlink():
        if target.is_symlink() or not target.is_file():
            raise ValueError("Unsafe backup target")
        with closing(sqlite3.connect(target.resolve().as_uri() + "?mode=ro", uri=True)) as existing:
            if existing.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Existing snapshot is damaged")
        return "Verified daily snapshot already exists"
    if shutil.disk_usage(directory).free < MAX_BYTES * 2:
        raise OSError("Insufficient backup disk space")
    fd, temp = tempfile.mkstemp(prefix=".snapshot-", dir=directory)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)) as src:
            page_count = src.execute("PRAGMA page_count").fetchone()[0]
            page_size = src.execute("PRAGMA page_size").fetchone()[0]
            if page_count * page_size > MAX_BYTES:
                raise ValueError("Database exceeds backup size limit")
            with closing(sqlite3.connect(temp, timeout=5)) as dest:
                src.backup(dest, pages=128)
                if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Backup integrity check failed")
                dest.commit()
        if Path(temp).stat().st_size > MAX_BYTES:
            raise ValueError("Backup exceeds size limit")
        os.chmod(temp, 0o600)
        os.replace(temp, target)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)
    backups = sorted((p for p in directory.iterdir() if NAME.fullmatch(p.name) and p.is_file() and not p.is_symlink()), reverse=True)
    for i, p in enumerate(backups):
        created = dt.date.fromisoformat(p.name[6:16])
        if i >= MAX_SNAPSHOTS or (day-created).days >= 14:
            p.unlink()
    return "New snapshot verified"
