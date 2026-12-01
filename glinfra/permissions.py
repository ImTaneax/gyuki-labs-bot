"""Discord permission bit flags (https://discord.com/developers/docs/topics/permissions).

Names match discord.py's ``Permissions`` attributes so config files read naturally.
"""
from __future__ import annotations

from typing import Iterable

FLAGS: dict[str, int] = {
    "create_instant_invite": 1 << 0,
    "kick_members": 1 << 1,
    "ban_members": 1 << 2,
    "administrator": 1 << 3,
    "manage_channels": 1 << 4,
    "manage_guild": 1 << 5,
    "add_reactions": 1 << 6,
    "view_audit_log": 1 << 7,
    "priority_speaker": 1 << 8,
    "stream": 1 << 9,
    "view_channel": 1 << 10,
    "send_messages": 1 << 11,
    "send_tts_messages": 1 << 12,
    "manage_messages": 1 << 13,
    "embed_links": 1 << 14,
    "attach_files": 1 << 15,
    "read_message_history": 1 << 16,
    "mention_everyone": 1 << 17,
    "use_external_emojis": 1 << 18,
    "view_guild_insights": 1 << 19,
    "connect": 1 << 20,
    "speak": 1 << 21,
    "mute_members": 1 << 22,
    "deafen_members": 1 << 23,
    "move_members": 1 << 24,
    "use_voice_activation": 1 << 25,
    "change_nickname": 1 << 26,
    "manage_nicknames": 1 << 27,
    "manage_roles": 1 << 28,
    "manage_webhooks": 1 << 29,
    "manage_expressions": 1 << 30,
    "use_application_commands": 1 << 31,
    "request_to_speak": 1 << 32,
    "manage_events": 1 << 33,
    "manage_threads": 1 << 34,
    "create_public_threads": 1 << 35,
    "create_private_threads": 1 << 36,
    "use_external_stickers": 1 << 37,
    "send_messages_in_threads": 1 << 38,
    "use_embedded_activities": 1 << 39,
    "moderate_members": 1 << 40,
    "view_creator_monetization_analytics": 1 << 41,
    "use_soundboard": 1 << 42,
    "create_expressions": 1 << 43,
    "create_events": 1 << 44,
    "use_external_sounds": 1 << 45,
    "send_voice_messages": 1 << 46,
    "send_polls": 1 << 49,
    "use_external_apps": 1 << 50,
}

# Permissions that let a holder change the server, other members or messages
# that are not their own. Self-assignable roles must never carry any of them.
PRIVILEGED: frozenset[str] = frozenset({
    "administrator", "manage_guild", "manage_roles", "manage_channels", "manage_webhooks",
    "kick_members", "ban_members", "moderate_members", "manage_messages", "manage_threads",
    "manage_nicknames", "mention_everyone", "view_audit_log", "manage_events",
    "manage_expressions", "mute_members", "deafen_members", "move_members",
    "view_guild_insights", "view_creator_monetization_analytics",
})

# Exactly what the community bot needs for provisioning + runtime. No administrator.
BOT_PERMISSIONS: tuple[str, ...] = (
    "manage_guild",          # community settings, onboarding, welcome screen, AutoMod
    "manage_roles",          # create roles, assign self-roles / level roles
    "manage_channels",       # create channels and overwrites
    "view_audit_log",        # audit summaries for staff
    "view_channel", "send_messages", "send_messages_in_threads", "embed_links", "attach_files",
    "read_message_history", "add_reactions", "use_external_emojis",
    "manage_messages",       # edit/pin its own panels, starboard cleanup
    "manage_threads", "create_private_threads", "create_public_threads",  # tickets, forum posts
    "moderate_members",      # (optional) timeouts from report review buttons
)


def to_bits(names: Iterable[str]) -> int:
    value = 0
    for name in names:
        try:
            value |= FLAGS[name]
        except KeyError as exc:
            raise ValueError(f"unknown permission name: {name!r}") from exc
    return value


def from_bits(value: int) -> list[str]:
    return [name for name, bit in FLAGS.items() if value & bit]


def bot_permission_integer() -> int:
    return to_bits(BOT_PERMISSIONS)
