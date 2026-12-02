import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord

from bot.cogs.roles import GROUPS, RolePanel, RoleSelect, member_lock, role_panel_embed, self_roles


def test_persistent_panel_and_fallback():
    async def exercise():
        panel = RolePanel(object())
        assert panel.is_persistent()
        assert [x.custom_id for x in panel.children] == [f"gl:roles:{g}" for g in GROUPS]
        assert [x.row for x in panel.children] == [0, 1, 2, 3]
        assert all(isinstance(x, discord.ui.Select) for x in panel.children)
        assert [x.placeholder for x in panel.children] == list(GROUPS.values())
        for x in panel.children:
            assert x.min_values == 0 and x.max_values == len(x.options)
            assert all(not option.default for option in x.options)
        assert "Channels & Roles" in role_panel_embed().description
        assert "/hardware" in role_panel_embed().description
        assert all(0 < len(x) <= 25 for x in self_roles().values())
    asyncio.run(exercise())


def test_lock_identity():
    async def exercise():
        a = member_lock(1, 2)
        assert member_lock(1, 2) is a
        assert member_lock(1, 3) is not a
    asyncio.run(exercise())


def test_private_defaults_and_stale_selection():
    async def exercise():
        names = self_roles()["hardware"]
        old = SimpleNamespace(id=2, roles=[SimpleNamespace(name=names[0])])
        fresh = SimpleNamespace(id=2, roles=[], add_roles=AsyncMock(), remove_roles=AsyncMock())
        menu = RoleSelect(SimpleNamespace(guild_id=1), "hardware", names, old)
        assert [o.value for o in menu.options if o.default] == [names[0]]
        menu._values = [names[0]]
        interaction = SimpleNamespace(user=old, response=SimpleNamespace(defer=AsyncMock()),
                                      followup=SimpleNamespace(send=AsyncMock()))
        async def fetch(user_id):
            interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
            assert user_id == 2
            return fresh
        interaction.guild = SimpleNamespace(id=1, me=object(), fetch_member=fetch)
        await menu.callback(interaction)
        assert "roles changed" in interaction.followup.send.call_args.args[0]
        fresh.add_roles.assert_not_awaited()
        fresh.remove_roles.assert_not_awaited()
    asyncio.run(exercise())


def test_wrong_guild_fails_closed():
    async def exercise():
        interaction = SimpleNamespace(guild=SimpleNamespace(id=999), response=SimpleNamespace(defer=AsyncMock()),
                                      followup=SimpleNamespace(send=AsyncMock()))
        await RolePanel(SimpleNamespace(guild_id=1)).children[0].callback(interaction)
        interaction.response.defer.assert_awaited_once()
        assert "unavailable" in interaction.followup.send.call_args.args[0]
    asyncio.run(exercise())
