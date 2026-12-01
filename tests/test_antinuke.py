import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord

from bot.cogs.security import Security


class Role(SimpleNamespace):
    def __lt__(self, other):
        return self.position < other.position

    def is_default(self):
        return self.position == 0


def make(actor_id=42, owner_id=1):
    top = Role(position=10, managed=False)
    staff = Role(position=5, managed=False)
    actor = MagicMock(id=actor_id, bot=False, mention="@actor", roles=[Role(position=0, managed=False), staff])
    actor.remove_roles, actor.timeout = AsyncMock(), AsyncMock()
    guild = MagicMock(id=7, owner_id=owner_id, me=SimpleNamespace(top_role=top))
    guild.get_member.return_value = actor
    bot = MagicMock(guild_id=7, cfg={"security": {"nuke_actions": 3, "nuke_window_seconds": 60}}, user=SimpleNamespace(id=99))
    bot.get_cog.return_value = None
    cog = Security.__new__(Security)
    Security.__init__.__wrapped__ if False else None
    cog.bot, cog.destructive, cog.nuke_limit, cog.nuke_window = bot, __import__("collections").defaultdict(
        __import__("collections").deque), 3, 60
    cog.alert = AsyncMock()
    cog._actor = AsyncMock(return_value=actor)
    return cog, guild, actor, staff


def test_three_deletions_strip_roles_and_timeout():
    cog, guild, actor, staff = make()
    for i in range(3):
        asyncio.run(cog.destructive_action(guild, discord.AuditLogAction.channel_delete, i, "Channel"))
    actor.remove_roles.assert_awaited_once()
    assert staff in actor.remove_roles.await_args.args
    actor.timeout.assert_awaited_once()


def test_two_deletions_only_alert():
    cog, guild, actor, _ = make()
    for i in range(2):
        asyncio.run(cog.destructive_action(guild, discord.AuditLogAction.role_delete, i, "Role"))
    actor.remove_roles.assert_not_awaited()
    assert cog.alert.await_count == 2


def test_owner_is_never_restricted():
    cog, guild, actor, _ = make(actor_id=1, owner_id=1)
    for i in range(5):
        asyncio.run(cog.destructive_action(guild, discord.AuditLogAction.channel_delete, i, "Channel"))
    actor.remove_roles.assert_not_awaited()
    cog.alert.assert_not_awaited()
