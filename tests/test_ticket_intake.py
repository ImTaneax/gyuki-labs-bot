import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from bot.cogs.ticket_intake import native_scope, external_scope, TicketIntake, alert_text

def test_scope_and_no_public_ticket():
    assert native_scope("ticket-0001-Game does not start", 1, 1, 12, False, False)
    assert native_scope("ticket-0002-Textures and graphics", 1, 1, 12, False, False)
    assert not native_scope("ticket-0001-Crash", 2, 1, 12, False, False)
    assert not native_scope("ticket-0001-Crash", 1, 1, 11, False, False)
    assert not native_scope("ticket-0001-Crash", 1, 1, 12, True, False)
    assert not native_scope("ticket-0001-Crash", 1, 1, 12, False, True)
    assert not native_scope("ticket-0001-unknown", 1, 1, 12, False, False)
    assert external_scope("ticket-0001","SUPPORT CENTER",False,False)
    assert not external_scope("create-ticket","SUPPORT CENTER",False,False)
    assert not external_scope("ticket-0001","SUPPORT CENTER",True,False)
    assert not external_scope("ticket-0001","SUPPORT CENTER",False,True)
    assert not external_scope("ticket-0001","PRIVATE STAFF",False,False)

def test_delivery_once_and_recovery_dedup():
    async def scenario():
        cog=object.__new__(TicketIntake)
        state={}
        bot_id=10
        async def get_state(t,d): return state.get((t,d))
        async def put_state(t,d,v): state[t,d]=v
        cog.get_state=get_state
        cog.put_state=put_state
        cog.bot=SimpleNamespace(user=SimpleNamespace(id=bot_id))
        async def send(content, **kw): return SimpleNamespace(author=SimpleNamespace(id=bot_id),content=content)
        staff=SimpleNamespace(send=AsyncMock(side_effect=send))
        owner=SimpleNamespace(id=20,send=AsyncMock(side_effect=send))
        guild=SimpleNamespace(id=30,owner=owner,owner_id=20)
        assert await cog.deliver(guild,40,staff,[])
        assert await cog.deliver(guild,40,staff,[])
        assert staff.send.await_count==1 and owner.send.await_count==1
        recovery=SimpleNamespace(author=SimpleNamespace(id=bot_id),content="GL ticket intake recovery 2026-12-03\n- <#41>")
        assert await cog.deliver(guild,41,staff,[recovery])
        assert staff.send.await_count==1 and owner.send.await_count==1
        assert state[(41,"owner")]=="sent"
        assert "https://discord.com/channels/30/40" in alert_text(30,40)
    asyncio.run(scenario())
