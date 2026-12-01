"""In-memory stand-in for the subset of the Discord REST API the provisioner uses.

It enforces the constraints that matter for provisioning (community-only channel
types, onboarding requirements, no deletes) so tests and the ``--offline``
preview exercise the same code path as a real run. It is NOT a substitute for a
test against a real guild; see docs/TEST_RESULTS.md.
"""
from __future__ import annotations

import copy
import itertools
import re
from typing import Any

from .discord_rest import DiscordHTTPError


class FakeDiscord:
    def __init__(self, guild_id: str = "100000000000000001", bot_id: str = "200000000000000002",
                 community: bool = False):
        self._ids = itertools.count(300000000000000000)
        self.guild_id, self.bot_id = guild_id, bot_id
        self.calls: list[tuple[str, str]] = []
        self.guild: dict[str, Any] = {
            "id": guild_id, "name": "Test", "features": ["COMMUNITY"] if community else [],
            "verification_level": 0, "explicit_content_filter": 0, "default_message_notifications": 0,
            "rules_channel_id": None, "public_updates_channel_id": None, "system_channel_id": None,
            "afk_channel_id": None, "afk_timeout": 300, "safety_alerts_channel_id": None,
            "description": None, "preferred_locale": "en-US", "owner_id": "1",
        }
        bot_role = {"id": self._id(), "name": "Gyuki Labs Bot", "permissions": "0", "position": 200,
                    "color": 0, "hoist": False, "mentionable": False, "managed": True,
                    "tags": {"bot_id": bot_id}}
        self.roles: list[dict[str, Any]] = [
            {"id": guild_id, "name": "@everyone", "permissions": "0", "position": 0, "color": 0,
             "hoist": False, "mentionable": False, "managed": False},
            bot_role,
        ]
        self.bot_member = {"user": {"id": bot_id}, "roles": [bot_role["id"]]}
        self.channels: list[dict[str, Any]] = []
        self.automod: list[dict[str, Any]] = []
        self.welcome: dict[str, Any] = {"description": None, "welcome_channels": [], "enabled": False}
        self.onboarding: dict[str, Any] = {"guild_id": guild_id, "prompts": [], "default_channel_ids": [],
                                           "enabled": False, "mode": 0}
        self.messages: dict[str, list[dict[str, Any]]] = {}
        self.invites: list[dict[str, Any]] = []

    def _id(self) -> str:
        return str(next(self._ids))

    def close(self) -> None:
        pass

    # ------------------------------------------------------------------ dispatch
    def request(self, method: str, path: str, *, json_body: Any = None, files=None, reason=None, params=None):
        self.calls.append((method, path))
        if method == "DELETE":
            raise AssertionError(f"provisioner must never delete: {path}")
        body = copy.deepcopy(json_body)
        g = self.guild_id
        routes = [
            ("GET", r"/users/@me", lambda: {"id": self.bot_id, "username": "Gyuki Labs Bot", "bot": True}),
            ("GET", rf"/guilds/{g}/members/{self.bot_id}", lambda: self.bot_member),
            ("GET", rf"/guilds/{g}", lambda: self.guild),
            ("PATCH", rf"/guilds/{g}", lambda: self._patch_guild(body)),
            ("GET", rf"/guilds/{g}/roles", lambda: self.roles),
            ("POST", rf"/guilds/{g}/roles", lambda: self._create_role(body)),
            ("PATCH", rf"/guilds/{g}/roles", lambda: self._role_positions(body)),
            ("PATCH", rf"/guilds/{g}/roles/(\d+)", lambda rid: self._patch(self.roles, rid, body)),
            ("GET", rf"/guilds/{g}/channels", lambda: self.channels),
            ("POST", rf"/guilds/{g}/channels", lambda: self._create_channel(body)),
            ("PATCH", rf"/guilds/{g}/channels", lambda: self._channel_positions(body)),
            ("PATCH", r"/channels/(\d+)", lambda cid: self._patch_channel(cid, body)),
            ("GET", rf"/guilds/{g}/auto-moderation/rules", lambda: self.automod),
            ("POST", rf"/guilds/{g}/auto-moderation/rules", lambda: self._create_automod(body)),
            ("PATCH", rf"/guilds/{g}/auto-moderation/rules/(\d+)", lambda rid: self._patch(self.automod, rid, body)),
            ("GET", rf"/guilds/{g}/welcome-screen", lambda: self.welcome),
            ("PATCH", rf"/guilds/{g}/welcome-screen", lambda: self._patch_welcome(body)),
            ("GET", rf"/guilds/{g}/onboarding", lambda: self.onboarding),
            ("PUT", rf"/guilds/{g}/onboarding", lambda: self._put_onboarding(body)),
            ("GET", rf"/guilds/{g}/invites", lambda: self.invites),
            ("POST", r"/channels/(\d+)/invites", lambda cid: self._invite(cid, body)),
            ("GET", r"/channels/(\d+)/messages", lambda cid: list(reversed(self.messages.get(cid, [])))),
            ("POST", r"/channels/(\d+)/messages", lambda cid: self._post_message(cid, body, files)),
            ("PATCH", r"/channels/(\d+)/messages/(\d+)", lambda cid, mid: self._patch_message(cid, mid, body)),
        ]
        for m, pattern, fn in routes:
            match = re.fullmatch(pattern, path)
            if m == method and match:
                return copy.deepcopy(fn(*match.groups()))
        raise DiscordHTTPError(404, method, path, "fake: route not implemented")

    # ------------------------------------------------------------------ handlers
    def _err(self, msg: str):
        raise DiscordHTTPError(400, "?", "?", msg)

    def _patch(self, coll, oid, body):
        for o in coll:
            if o["id"] == oid:
                o.update(body)
                return o
        raise DiscordHTTPError(404, "PATCH", oid, "unknown object")

    def _patch_guild(self, body):
        if "COMMUNITY" in body.get("features", []) and "COMMUNITY" not in self.guild["features"]:
            rules = body.get("rules_channel_id") or self.guild["rules_channel_id"]
            updates = body.get("public_updates_channel_id") or self.guild["public_updates_channel_id"]
            if not rules or not updates:
                self._err("community requires rules and public updates channels")
            if body.get("verification_level", self.guild["verification_level"]) < 1:
                self._err("community requires verification level >= 1")
            if body.get("explicit_content_filter", self.guild["explicit_content_filter"]) != 2:
                self._err("community requires explicit content filter for all members")
        self.guild.update(body)
        return self.guild

    def _create_role(self, body):
        if len(self.roles) >= 250:
            self._err("max roles")
        role = {"id": self._id(), "name": body["name"], "permissions": body.get("permissions", "0"),
                "color": body.get("color", 0), "hoist": body.get("hoist", False),
                "mentionable": body.get("mentionable", False), "managed": False, "position": 1}
        self.roles.append(role)
        return role

    def _role_positions(self, body):
        top_bot = max(r["position"] for r in self.roles if r.get("managed"))
        for item in body:
            role = next(r for r in self.roles if r["id"] == item["id"])
            if role["position"] >= top_bot or item["position"] >= top_bot + 1:
                self._err("cannot move a role above the bot's highest role")
            role["position"] = item["position"]
        return self.roles

    def _create_channel(self, body):
        if body.get("type") in (5, 13, 15, 16) and "COMMUNITY" not in self.guild["features"]:
            self._err(f"channel type {body.get('type')} requires COMMUNITY")
        ch = {"id": self._id(), "guild_id": self.guild_id, "position": len(self.channels),
              "permission_overwrites": [], "parent_id": None, "topic": None, **body}
        if ch["type"] in (15, 16):
            ch["available_tags"] = [{"id": self._id(), **t} for t in body.get("available_tags", [])]
        self.channels.append(ch)
        return ch

    def _patch_channel(self, cid, body):
        if "available_tags" in body:
            body["available_tags"] = [t if t.get("id") else {"id": self._id(), **t} for t in body["available_tags"]]
        return self._patch(self.channels, cid, body)

    def _channel_positions(self, body):
        for item in body:
            self._patch(self.channels, item["id"], {k: v for k, v in item.items() if k != "id"})

    def _create_automod(self, body):
        rule = {"id": self._id(), "guild_id": self.guild_id, "creator_id": self.bot_id, **body}
        self.automod.append(rule)
        return rule

    def _patch_welcome(self, body):
        if "COMMUNITY" not in self.guild["features"]:
            self._err("welcome screen requires COMMUNITY")
        self.welcome.update(body)
        return self.welcome

    def _put_onboarding(self, body):
        if "COMMUNITY" not in self.guild["features"]:
            self._err("onboarding requires COMMUNITY")
        if body.get("enabled") and len(body.get("default_channel_ids", [])) < 7:
            self._err("onboarding requires 7 default channels")
        known = {c["id"] for c in self.channels}
        role_ids = {r["id"] for r in self.roles}
        for cid in body.get("default_channel_ids", []):
            if cid not in known:
                self._err(f"unknown channel {cid}")
        for p in body.get("prompts", []):
            for o in p["options"]:
                if not set(o.get("role_ids", [])) <= role_ids or not set(o.get("channel_ids", [])) <= known:
                    self._err("option references unknown ids")
        self.onboarding.update(body)
        return self.onboarding

    def _invite(self, cid, body):
        inv = {"code": f"fake{len(self.invites)}", "channel": {"id": cid}, "max_age": body.get("max_age", 86400),
               "max_uses": body.get("max_uses", 0), "temporary": body.get("temporary", False)}
        self.invites.append(inv)
        return inv

    def _post_message(self, cid, body, files):
        if not any(c["id"] == cid for c in self.channels):
            raise DiscordHTTPError(404, "POST", cid, "unknown channel")
        msg = {"id": self._id(), "channel_id": cid, "author": {"id": self.bot_id, "bot": True},
               "attachments": [{"id": self._id(), "filename": f.name} for f in (files or [])], **body}
        self.messages.setdefault(cid, []).append(msg)
        return msg

    def _patch_message(self, cid, mid, body):
        for m in self.messages.get(cid, []):
            if m["id"] == mid:
                m.update(body)
                return m
        raise DiscordHTTPError(404, "PATCH", mid, "unknown message")
