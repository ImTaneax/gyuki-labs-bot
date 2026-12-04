from types import SimpleNamespace as NS
from bot.cogs.verification import eligible, safe_role, Verification, SCREENING
import asyncio
from unittest.mock import AsyncMock


class Role:
    def __init__(self, name="Verified", pos=1, perms=0, managed=False):
        self.name, self.pos, self.managed = name, pos, managed
        self.permissions = NS(value=perms)
    def __ge__(self, other):
        return self.pos >= other.pos


def fixture():
    r = Role()
    guild = NS(id=123, features=[SCREENING], roles=[r], channels=[],
               me=NS(guild_permissions=NS(manage_roles=True), top_role=Role("Bot", 10)))
    return guild, r


def test_verification_safety():
    g, r = fixture()
    assert safe_role(g) is r
    g.features = []
    assert safe_role(g) is None
    g.features = [SCREENING]
    g.me.guild_permissions.manage_roles = False
    assert safe_role(g) is None
    g.me.guild_permissions.manage_roles = True
    r.permissions.value = 8
    assert safe_role(g) is None
    r.permissions.value = 0
    g.channels = [NS(name="PRIVATE STAFF", category=None, permissions_for=lambda role: NS(view_channel=True))]
    assert safe_role(g) is None
    g.channels = []
    g.roles.append(Role())
    assert safe_role(g) is None


def test_verification_pending_and_grant_readback():
    g, r = fixture()
    m = NS(id=1, guild=g, bot=False, pending=False, roles=[], add_roles=AsyncMock())
    assert eligible(m, r)
    for pending in (True, None):
        m.pending = pending
        assert not eligible(m, r)
    m.pending = False
    m.bot = True
    assert not eligible(m, r)
    m.bot = False
    async def scenario():
        f = Verification.__new__(Verification)
        # A stale eligible record must not bypass screening if fresh state is pending.
        g.fetch_member = AsyncMock(return_value=NS(bot=False, pending=True, roles=[]))
        assert not await f.grant(m, r)
        m.add_roles.assert_not_awaited()
        confirmed = NS(bot=False, pending=False, roles=[r])
        g.fetch_member = AsyncMock(side_effect=[m, confirmed])
        assert await f.grant(m, r)
        m.add_roles.assert_awaited_once()
        assert not eligible(confirmed, r)
    asyncio.run(scenario())
