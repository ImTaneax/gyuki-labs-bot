import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from bot.cogs.roles import GROUPS, RolePanel, RoleSelect, member_lock, role_panel_embed, role_safe, self_roles


def test_persistent_panel_and_fallback():
    async def exercise():
        panel = RolePanel(object())
        assert panel.is_persistent()
        assert [x.custom_id for x in panel.children] == [f"gl:role-group:{g}" for g in GROUPS]
        assert [x.row for x in panel.children] == [0, 1, 2, 3]
        assert "Channels & Roles" in role_panel_embed().description
        assert all(0 < len(x) <= 25 for x in self_roles().values())
    asyncio.run(exercise())


def test_lock_identity():
    async def exercise():
        a = member_lock(1, 2)
        assert member_lock(1, 2) is a
        assert member_lock(1, 3) is not a
    asyncio.run(exercise())


def test_private_defaults_and_ack_before_fetch():
    async def exercise():
        bot = SimpleNamespace(guild_id=1)
        role = SimpleNamespace(name="NVIDIA RTX")
        member = SimpleNamespace(id=2, roles=[role])
        interaction = SimpleNamespace(id=7, user=member, response=SimpleNamespace(defer=AsyncMock()),
                                      followup=SimpleNamespace(send=AsyncMock()))
        async def fetch(user_id):
            interaction.response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)
            assert user_id == 2
            return member
        interaction.guild = SimpleNamespace(id=1, fetch_member=fetch)
        await RolePanel(bot).children[0].callback(interaction)
        view = interaction.followup.send.call_args.kwargs["view"]
        assert interaction.followup.send.call_args.kwargs["ephemeral"]
        assert isinstance(view.children[0], RoleSelect)
        assert [o.value for o in view.children[0].options if o.default] == ["NVIDIA RTX"]
    asyncio.run(exercise())


def test_wrong_guild_fails_closed():
    async def exercise():
        interaction = SimpleNamespace(guild=SimpleNamespace(id=999), response=SimpleNamespace(defer=AsyncMock()),
                                      followup=SimpleNamespace(send=AsyncMock()))
        await RolePanel(SimpleNamespace(guild_id=1)).children[0].callback(interaction)
        interaction.response.defer.assert_awaited_once()
        assert "unavailable" in interaction.followup.send.call_args.args[0]
    asyncio.run(exercise())
