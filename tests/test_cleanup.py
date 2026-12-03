from types import SimpleNamespace
from unittest.mock import Mock
import discord
from bot.cogs.moderation import cleanup_allowed, cleanup_match

def test_cleanup_owner_and_scope():
    channel = Mock(spec=discord.TextChannel)
    channel.name = "🎰・casino-games"
    channel.category = SimpleNamespace(name="COMMUNITY ARCADE")
    guild = SimpleNamespace(id=12, owner_id=34)
    i = SimpleNamespace(guild=guild, channel=channel, user=SimpleNamespace(id=34))
    assert cleanup_allowed(i, 12)
    assert not cleanup_allowed(i, 13)
    i.user.id = 35
    assert not cleanup_allowed(i, 12)
    i.user.id = 34
    channel.category.name = "PRIVATE STAFF"
    assert not cleanup_allowed(i, 12)
    channel.category.name = "COMMUNITY ARCADE"
    channel.name = "ticket-1234"
    assert not cleanup_allowed(i, 12)
    i.channel = Mock(spec=discord.Thread)
    assert not cleanup_allowed(i, 12)

def test_cleanup_preserves_pins_and_filters():
    message = SimpleNamespace(pinned=False, author=SimpleNamespace(id=10))
    assert cleanup_match(message)
    assert cleanup_match(message, 10)
    assert not cleanup_match(message, 11)
    message.pinned = True
    assert not cleanup_match(message)
    assert not cleanup_match(message, 10)
