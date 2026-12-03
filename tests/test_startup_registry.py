import asyncio
from unittest.mock import AsyncMock, patch
from discord import app_commands
from bot.app import GyukiBot
from bot.logic.command_guide import PUBLIC, guide_fields

def test_all_extensions_load_and_public_commands_match(tmp_path, monkeypatch):
    monkeypatch.setenv("DISCORD_GUILD_ID", "1577164396008837120")
    monkeypatch.setenv("GYUKI_DB", str(tmp_path / "startup.sqlite3"))
    async def scenario():
        async with GyukiBot() as bot:
            with patch.object(bot.tree, "sync", new=AsyncMock(return_value=[])):
                await bot.setup_hook()
            names = {c.qualified_name for c in bot.tree.walk_commands() if isinstance(c, app_commands.Command)}
            expected = {name for group in PUBLIC.values() for name in group}
            assert expected <= names
            assert not ({"daily", "balance", "shop", "buy", "blackjack", "roulette", "slots"} & names)
            assert {"lab migrate","diagnose","achievements","challenge","suggest-vote","suggest-results"} <= names
            assert {"lab collect", "benchmark compare", "events", "clear", "suggest-status"} <= names
            assert len(guide_fields(names)) == len(PUBLIC)
            for name in list(bot.cogs):
                await bot.remove_cog(name)
    asyncio.run(scenario())
