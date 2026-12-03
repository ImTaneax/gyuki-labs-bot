from types import SimpleNamespace
import asyncio
from unittest.mock import AsyncMock

from bot.cogs.feeds import Feeds


def test_source_failure_isolated():
    async def scenario():
        f = object.__new__(Feeds)
        f.health = {}
        bad = AsyncMock(side_effect=RuntimeError("remote failure"))
        good = AsyncMock()
        assert await f._isolated("test", bad) is False
        assert f.health["test"].startswith("FAILED (RuntimeError)")
        assert await f._isolated("test", good) is True
        assert f.health["test"].startswith("OK")
        good.assert_awaited_once()
    asyncio.run(scenario())


def test_release_state_not_advanced_when_post_fails():
    async def scenario():
        f = object.__new__(Feeds)
        f.health = {}
        f.get = AsyncMock(return_value=[{"id": 2, "tag_name": "v2", "html_url": "https://github.com/a/b/releases/tag/v2"}])
        f.state = AsyncMock(return_value=["1"])
        f.save = AsyncMock()
        f.send = AsyncMock(side_effect=RuntimeError("channel missing"))
        assert await f._isolated("release", f.check_releases, "a/b", "releases", True) is False
        f.save.assert_not_awaited()
    asyncio.run(scenario())


def test_release_promoted_after_empty_stable_baseline():
    async def scenario():
        f = object.__new__(Feeds)
        f.health = {}
        f.get = AsyncMock(return_value=[{"id": 2, "tag_name": "v2", "html_url": "https://github.com/a/b/releases/tag/v2"}])
        f.state = AsyncMock(return_value=[])
        f.save = AsyncMock()
        f.send = AsyncMock()
        await f.check_releases("a/b", "releases", True)
        f.send.assert_awaited_once()
        assert f.send.await_args.kwargs["own_release"] is True
        assert f.save.await_args.args[1] == ["2"]
    asyncio.run(scenario())


def test_own_release_never_falls_back_to_other_channel():
    async def scenario():
        f = object.__new__(Feeds)
        f.health = {}
        f.bot = SimpleNamespace(channel=lambda key: None)
        f.cfg = {}
        assert await f._isolated("release", f.send, "releases", SimpleNamespace(url="https://github.com/a/b"), own_release=True) is False
    asyncio.run(scenario())
