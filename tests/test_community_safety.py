import asyncio
from types import SimpleNamespace
from unittest.mock import Mock, patch

import discord

from bot.db import DB
from bot.cogs.community import starboard_source_allowed


def test_atomic_xp_and_duplicate_thanks(tmp_path):
    async def exercise():
        db = DB(tmp_path / "test.sqlite3")
        await db.open()
        try:
            await asyncio.gather(*(db.grant_xp(1, 10, "2026-12-01", 100) for _ in range(30)))
            row = await db.user(1)
            assert row["xp"] == 100 and row["xp_today"] == 100
            await asyncio.gather(*(db.grant_xp(1, 7, "2026-12-01") for _ in range(10)))
            row = await db.user(1)
            assert row["xp"] == 170 and row["xp_today"] == 170
            await db.grant_xp(1, 10, "2026-12-02", 100)
            row = await db.user(1)
            assert row["xp"] == 180 and row["xp_today"] == 10
            results = await asyncio.gather(*(db.record_thanks(1, 2, "2026-12-01") for _ in range(10)))
            assert sum(results) == 1
        finally:
            await db.close()
    asyncio.run(exercise())


def test_starboard_public_only():
    guild = SimpleNamespace(default_role=object())
    def channel(name, ident, view=True, nsfw=False):
        obj = Mock(spec=discord.TextChannel)
        obj.id, obj.name = ident, name
        obj.permissions_for.return_value = SimpleNamespace(view_channel=view)
        obj.is_nsfw.return_value = nsfw
        return obj
    board = channel("hall-of-fame", 2)
    assert starboard_source_allowed(channel("general", 1), board, guild)
    assert not starboard_source_allowed(channel("general", 1, view=False), board, guild)
    assert not starboard_source_allowed(channel("general", 1, nsfw=True), board, guild)
    assert not starboard_source_allowed(channel("ticket-0002", 1), board, guild)
    assert not starboard_source_allowed(channel("staff-chat", 1), board, guild)
    assert not starboard_source_allowed(Mock(spec=discord.Thread), board, guild)
    assert not starboard_source_allowed(channel("general", 1), channel("hall-of-fame", 2, view=False), guild)
