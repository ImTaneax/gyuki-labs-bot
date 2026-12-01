"""Idempotent, additive guild provisioner.

Guarantees
- Never deletes anything (no DELETE request exists in this module).
- Re-running on an up-to-date guild performs zero writes.
- Dry-run performs zero writes and reports what would change.
- Overwrites for roles/members not mentioned in the config are preserved.
- A JSON backup of the guild state is written before the first write.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .. import embeds as E
from ..discord_rest import DiscordHTTPError
from ..config import base_name, CHANNEL_TYPES, COMMUNITY_ONLY_TYPES, CONFIG_DIR, Channel, ServerConfig, load_content, load_status
from ..permissions import from_bits, to_bits

log = logging.getLogger("glinfra.provision")
ASSET_DIR = CONFIG_DIR.parent / "assets" / "png"
AUTOMOD_TRIGGER = {"keyword": 1, "spam": 3, "keyword_preset": 4, "mention_spam": 5, "member_profile": 6}
PRESETS = {"profanity": 1, "sexual_content": 2, "slurs": 3}
REASON = "Gyuki Labs provisioning"


@dataclass
class Action:
    kind: str      # create | update | skip | warn
    target: str
    detail: str = ""

    def __str__(self) -> str:
        return f"[{self.kind:6}] {self.target}" + (f" — {self.detail}" if self.detail else "")


@dataclass
class Report:
    actions: list[Action] = field(default_factory=list)

    def add(self, kind: str, target: str, detail: str = "") -> None:
        a = Action(kind, target, detail)
        self.actions.append(a)
        (log.warning if kind == "warn" else log.info)("%s", a)

    @property
    def writes(self) -> list[Action]:
        return [a for a in self.actions if a.kind in ("create", "update")]

    @property
    def warnings(self) -> list[Action]:
        return [a for a in self.actions if a.kind == "warn"]


def _hex_color(value) -> int:
    if not value:
        return 0
    return int(str(value).lstrip("#"), 16)


class Provisioner:
    def __init__(self, cfg: ServerConfig, api, guild_id: str, *, dry_run: bool = True,
                 backup_dir: Path | None = None, only: set[str] | None = None):
        self.cfg, self.api, self.gid, self.dry = cfg, api, str(guild_id), dry_run
        self.backup_dir = backup_dir
        self.only = only  # optional subset of steps
        self.report = Report()
        self._fake_ids = 0
        self._backed_up = False

    # ------------------------------------------------------------------ helpers
    def _get(self, path: str, **kw):
        return self.api.request("GET", path, **kw)

    def _write(self, method: str, path: str, body: Any, *, kind: str, target: str, detail: str = "",
               files: list[Path] | None = None) -> Any:
        self.report.add(kind, target, detail)
        if self.dry:
            self._fake_ids += 1
            fake = {"id": f"dry-{self._fake_ids}"}
            if isinstance(body, dict):
                fake.update(body)
            return fake
        self._backup()
        return self.api.request(method, path, json_body=body, reason=REASON, files=files)

    def _backup(self) -> None:
        if self._backed_up or not self.backup_dir:
            return
        self._backed_up = True
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        snap = {
            "taken_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "guild": self.guild, "roles": self.roles, "channels": self.channels,
            "automod": self._safe_get(f"/guilds/{self.gid}/auto-moderation/rules"),
            "welcome_screen": self._safe_get(f"/guilds/{self.gid}/welcome-screen"),
            "onboarding": self._safe_get(f"/guilds/{self.gid}/onboarding"),
        }
        path = self.backup_dir / f"guild-{self.gid}-{dt.datetime.now():%Y%m%d-%H%M%S}.json"
        path.write_text(json.dumps(snap, indent=2, ensure_ascii=False), encoding="utf-8")
        log.info("backup written to %s", path)

    def _safe_get(self, path: str):
        try:
            return self._get(path)
        except Exception as exc:  # backup must not block on optional endpoints
            return {"error": str(exc)}

    def _step(self, name: str) -> bool:
        return self.only is None or name in self.only

    # ------------------------------------------------------------------ state
    def load_state(self) -> None:
        self.me = self._get("/users/@me")
        self.guild = self._get(f"/guilds/{self.gid}")
        self.roles = self._get(f"/guilds/{self.gid}/roles")
        self.channels = self._get(f"/guilds/{self.gid}/channels")
        self.role_ids: dict[str, str] = {r["name"]: r["id"] for r in self.roles if not r.get("managed")}
        self.role_ids["@everyone"] = self.gid

    @property
    def community(self) -> bool:
        return "COMMUNITY" in self.guild.get("features", [])

    def channel_id(self, name: str) -> str | None:
        for c in self.channels:
            if base_name(c["name"]) == name and c["type"] != 4:
                return c["id"]
        return None

    def category_id(self, name: str) -> str | None:
        return next((c["id"] for c in self.channels if c["name"] == name and c["type"] == 4), None)

    # ------------------------------------------------------------------ run
    def run(self) -> Report:
        self.load_state()
        bot_member = self._safe_get(f"/guilds/{self.gid}/members/{self.me['id']}")
        self.bot_role_ids = set(bot_member.get("roles", [])) if isinstance(bot_member, dict) else set()
        if self._step("roles"):
            self.sync_roles()
        if self._step("channels"):
            self.sync_channels(community_pass=False)
        if self._step("community"):
            self.sync_community()
        if self._step("channels"):
            self.sync_channels(community_pass=True)
            self.sync_positions()
        if self._step("automod"):
            self.sync_automod()
        if self._step("welcome"):
            self.sync_welcome_screen()
        if self._step("onboarding"):
            self.sync_onboarding()
        if self._step("settings"):
            self.sync_guild_settings()
        if self._step("invite"):
            self.sync_invite()
        if self._step("messages"):
            self.sync_messages()
        self.report_unmanaged()
        return self.report

    # ------------------------------------------------------------------ roles
    def sync_roles(self) -> None:
        everyone = next(r for r in self.roles if r["id"] == self.gid)
        want = str(to_bits(self.cfg.raw.get("everyone_permissions", [])))
        if everyone["permissions"] != want:
            self._write("PATCH", f"/guilds/{self.gid}/roles/{self.gid}", {"permissions": want},
                        kind="update", target="role @everyone", detail="permissions")
        bot_bits = 0
        for r in self.roles:
            if r["id"] in self.bot_role_ids or r["id"] == self.gid:
                bot_bits |= int(r["permissions"])
        if bot_bits & to_bits(["administrator"]):
            bot_bits = (1 << 53) - 1
        self.owner_grants: dict[str, list[str]] = {}
        for spec in self.cfg.roles:
            want_bits = to_bits(spec.get("permissions", []))
            cur0 = next((r for r in self.roles if r["name"] == spec["name"] and not r.get("managed")), None)
            # Discord only lets a bot grant permissions it holds itself; keep anything the owner already granted.
            grant = (want_bits & bot_bits) | (int(cur0["permissions"]) & want_bits & ~bot_bits if cur0 else 0)
            missing = want_bits & ~grant
            if missing:
                self.owner_grants[spec["name"]] = from_bits(missing)
                self.report.add("warn", f"role {spec['name']}", "owner must grant: " + ", ".join(from_bits(missing)))
            body = {"name": spec["name"], "permissions": str(grant),
                    "color": _hex_color(spec.get("color")), "hoist": bool(spec.get("hoist", False)),
                    "mentionable": False}
            cur = next((r for r in self.roles if r["name"] == spec["name"] and not r.get("managed")), None)
            if cur is None:
                new = self._write("POST", f"/guilds/{self.gid}/roles", body, kind="create", target=f"role {spec['name']}")
                new.setdefault("position", 1)
                self.roles.append({**body, **new, "managed": False})
                self.role_ids[spec["name"]] = new["id"]
                continue
            diff = {k: v for k, v in body.items() if k != "mentionable" and cur.get(k) != v}
            if diff:
                self._write("PATCH", f"/guilds/{self.gid}/roles/{cur['id']}", diff,
                            kind="update", target=f"role {spec['name']}", detail=", ".join(sorted(diff)))
                cur.update(diff)

    def sync_role_positions(self) -> None:
        """Order managed roles as in the config, directly under the bot's top role."""
        bot_top = max((r["position"] for r in self.roles if r["id"] in self.bot_role_ids), default=None)
        if bot_top is None:
            self.report.add("warn", "role order", "bot role not found; skipped ordering")
            return
        managed_names = [r["name"] for r in self.cfg.roles]
        managed = [next(r for r in self.roles if r["name"] == n and not r.get("managed")) for n in managed_names
                   if any(r["name"] == n and not r.get("managed") for r in self.roles)]
        if any(r["position"] >= bot_top for r in managed):
            self.report.add("warn", "role order",
                            "some managed roles are above the bot's role; move the bot role to the top (Server Settings > Roles)")
            return
        current_order = [r["name"] for r in sorted(managed, key=lambda r: (-r["position"], r["id"]))]
        if current_order == [r["name"] for r in managed] and len({r["position"] for r in managed}) == len(managed):
            return
        others = sorted([r for r in self.roles if r not in managed and r["id"] != self.gid
                         and r["position"] < bot_top and r["id"] not in self.bot_role_ids],
                        key=lambda r: -r["position"])
        ordered = managed + others
        payload = [{"id": r["id"], "position": bot_top - 1 - i} for i, r in enumerate(ordered)
                   if bot_top - 1 - i >= 1]
        self._write("PATCH", f"/guilds/{self.gid}/roles", payload, kind="update", target="role order",
                    detail=f"{len(managed)} managed roles")
        for item in payload:
            for r in self.roles:
                if r["id"] == item["id"]:
                    r["position"] = item["position"]

    # ------------------------------------------------------------------ channels
    def _overwrites(self, ch: Channel, existing: list[dict] | None) -> list[dict]:
        out: dict[str, dict] = {}
        for target, spec in ch.overwrites.items():
            if target == "@bot":
                oid, otype = self.me["id"], 1
            else:
                oid, otype = self.role_ids.get(target), 0
            if not oid:
                self.report.add("warn", f"channel {ch.name}", f"overwrite target {target!r} has no id yet")
                continue
            out[oid] = {"id": oid, "type": otype, "allow": str(to_bits(spec.get("allow", []))),
                        "deny": str(to_bits(spec.get("deny", [])))}
        managed_ids = {self.role_ids.get(r["name"]) for r in self.cfg.roles} | {self.gid, self.me["id"]}
        for ow in existing or []:  # keep overwrites for roles/members this config does not manage
            if ow["id"] not in out and ow["id"] not in managed_ids:
                out[ow["id"]] = {"id": ow["id"], "type": int(ow["type"]), "allow": str(ow["allow"]), "deny": str(ow["deny"])}
        return sorted(out.values(), key=lambda o: o["id"])

    @staticmethod
    def _norm_ow(ows: list[dict]) -> list[tuple]:
        return sorted((o["id"], int(o["type"]), str(o["allow"]), str(o["deny"])) for o in ows or [])

    def _tags(self, ch: Channel, existing: list[dict] | None) -> list[dict]:
        existing = existing or []
        out = []
        for t in ch.tags:
            cur = next((e for e in existing if e["name"] == t["name"]), None)
            tag = {"name": t["name"], "moderated": bool(t.get("moderated", False)),
                   "emoji_id": None, "emoji_name": t.get("emoji")}
            if cur:
                tag["id"] = cur["id"]
            out.append(tag)
        names = {t["name"] for t in out}
        out += [e for e in existing if e["name"] not in names]  # keep hand-made tags
        return out[:20]

    @staticmethod
    def _norm_tags(tags: list[dict]) -> list[tuple]:
        return sorted((t["name"], bool(t.get("moderated")), t.get("emoji_name")) for t in tags or [])

    def _sync_one(self, ch: Channel, parent_id: str | None) -> None:
        cur = next((c for c in self.channels if base_name(c["name"]) == ch.name and
                    (c["type"] == 4) == (ch.type == "category")), None)
        want_type = 4 if ch.type == "category" else CHANNEL_TYPES[ch.type]
        body: dict[str, Any] = {"name": ch.display, "type": want_type,
                                "permission_overwrites": self._overwrites(ch, cur.get("permission_overwrites") if cur else None)}
        if ch.type != "category":
            body["parent_id"] = parent_id
        if ch.topic and ch.type in ("text", "announcement", "forum", "media"):
            body["topic"] = ch.topic[:1024]
        if ch.user_limit is not None:
            body["user_limit"] = ch.user_limit
        if ch.tags:
            body["available_tags"] = self._tags(ch, cur.get("available_tags") if cur else None)

        label = f"{'category' if ch.type == 'category' else 'channel'} {ch.name}"
        if cur is None:
            try:
                new = self._write("POST", f"/guilds/{self.gid}/channels", body, kind="create", target=label, detail=ch.type)
            except DiscordHTTPError as exc:
                if not (want_type == 16 and exc.status == 400):
                    raise
                # Media channels are not available on every API version: fall back to a forum (same post-based UX).
                body["type"] = want_type = 15
                self.report.add("warn", label, "media channel not supported by this API version; created as forum")
                new = self._write("POST", f"/guilds/{self.gid}/channels", body, kind="create", target=label, detail="forum")
            new.setdefault("type", want_type)
            new.setdefault("position", len(self.channels))
            self.channels.append({**body, **new})
            return
        diff: dict[str, Any] = {}
        if cur["name"] != ch.display:
            diff["name"] = ch.display
        if want_type == 16 and cur["type"] == 15:
            want_type = 15  # accepted fallback, see above
        if cur["type"] != want_type:
            if {cur["type"], want_type} == {0, 5} and self.community:
                diff["type"] = want_type
            else:
                self.report.add("warn", label, f"exists with type {cur['type']}, wanted {want_type}; left unchanged")
        if ch.type != "category" and cur.get("parent_id") != parent_id:
            diff["parent_id"] = parent_id
        if self._norm_ow(cur.get("permission_overwrites")) != self._norm_ow(body["permission_overwrites"]):
            diff["permission_overwrites"] = body["permission_overwrites"]
        if "topic" in body and (cur.get("topic") or None) != body["topic"]:
            diff["topic"] = body["topic"]
        if "user_limit" in body and cur.get("user_limit") != body["user_limit"]:
            diff["user_limit"] = body["user_limit"]
        if "available_tags" in body and self._norm_tags(cur.get("available_tags")) != self._norm_tags(body["available_tags"]):
            diff["available_tags"] = body["available_tags"]
        if diff:
            self._write("PATCH", f"/channels/{cur['id']}", diff, kind="update", target=label, detail=", ".join(sorted(diff)))
            cur.update(diff)

    def sync_channels(self, *, community_pass: bool) -> None:
        if not community_pass:
            for cat in self.cfg.categories:
                self._sync_one(cat, None)
        for ch in self.cfg.enabled_channels:
            needs_community = ch.type in COMMUNITY_ONLY_TYPES
            if needs_community != community_pass:
                continue
            if needs_community and not self.community and not self.dry:
                self.report.add("warn", f"channel {ch.name}", f"{ch.type} channels need a Community server; skipped")
                continue
            self._sync_one(ch, self.category_id(ch.category))

    def sync_positions(self) -> None:
        """Fix ordering only where the relative order differs (Discord renumbers positions itself)."""
        self.sync_role_positions()
        groups: list[list[str]] = [[self.category_id(c.name) for c in self.cfg.categories if self.category_id(c.name)]]
        for cat in self.cfg.categories:
            groups.append([cid for cid in (self.channel_id(c.name) for c in self.cfg.enabled_channels
                                           if c.category == cat.name) if cid])
        pos = {c["id"]: (c.get("position", 0), c["id"]) for c in self.channels}
        changes = []
        for ids in groups:
            if not ids or any(i.startswith("dry-") for i in ids):
                continue
            current = sorted(ids, key=lambda i: pos.get(i, (0, i)))
            if current != ids:
                base = min(pos[i][0] for i in ids)
                changes += [{"id": i, "position": base + n} for n, i in enumerate(ids)]
        if changes:
            self._write("PATCH", f"/guilds/{self.gid}/channels", changes, kind="update",
                        target="channel order", detail=f"{len(changes)} positions")
            for ch in self.channels:
                for c in changes:
                    if c["id"] == ch["id"]:
                        ch["position"] = c["position"]

    # ------------------------------------------------------------------ community
    def sync_community(self) -> None:
        s = self.cfg.server
        rules, updates = self.channel_id(s["rules_channel"]), self.channel_id(s["public_updates_channel"])
        body = {"rules_channel_id": rules, "public_updates_channel_id": updates,
                "description": " ".join(s["description"].split())}
        if not self.community:
            body.update({"features": sorted(set(self.guild.get("features", [])) | {"COMMUNITY"}),
                         "verification_level": max(1, s["verification_level"]),
                         "explicit_content_filter": 2})
            try:
                self._write("PATCH", f"/guilds/{self.gid}", body, kind="update", target="guild",
                            detail="enable Community (rules + updates channel, verification, content filter)")
            except DiscordHTTPError as exc:
                if exc.status != 403:
                    raise
                self.report.add("warn", "guild", "Community can only be enabled by an administrator: "
                                "Server Settings > Enable Community (rules channel: #rules, updates: #community-updates)")
                return
            self.guild.update(body)
            return
        diff = {k: v for k, v in body.items() if self.guild.get(k) != v}
        if diff:
            self._write("PATCH", f"/guilds/{self.gid}", diff, kind="update", target="guild", detail=", ".join(sorted(diff)))
            self.guild.update(diff)

    def sync_guild_settings(self) -> None:
        s = self.cfg.server
        body = {
            "verification_level": s["verification_level"],
            "explicit_content_filter": s["explicit_content_filter"],
            "default_message_notifications": s["default_message_notifications"],
            "afk_channel_id": self.channel_id(s["afk_channel"]),
            "afk_timeout": s["afk_timeout"],
            "system_channel_id": self.channel_id(s["system_channel"]),
            "preferred_locale": s["preferred_locale"],
        }
        if self.community and s.get("safety_alerts_channel"):
            body["safety_alerts_channel_id"] = self.channel_id(s["safety_alerts_channel"])
        diff = {k: v for k, v in body.items() if self.guild.get(k) != v}
        if diff:
            self._write("PATCH", f"/guilds/{self.gid}", diff, kind="update", target="guild settings", detail=", ".join(sorted(diff)))
            self.guild.update(diff)

    # ------------------------------------------------------------------ automod
    def _automod_body(self, spec: dict) -> dict:
        am = self.cfg.raw["automod"]
        alert = self.channel_id(am["alert_channel"])
        actions = []
        for a in spec["actions"]:
            if a == "block":
                actions.append({"type": 1, "metadata": {"custom_message": "Blocked by Gyuki Labs AutoMod. See #rules."}})
            elif a == "alert":
                if alert:
                    actions.append({"type": 2, "metadata": {"channel_id": alert}})
            elif a == "block_interaction":
                actions.append({"type": 4})
            elif isinstance(a, dict) and "timeout" in a:
                actions.append({"type": 3, "metadata": {"duration_seconds": int(a["timeout"])}})
        meta: dict[str, Any] = {}
        t = spec["trigger"]
        if t in ("keyword", "member_profile"):
            meta = {"keyword_filter": spec.get("keywords", []), "regex_patterns": spec.get("regex", []),
                    "allow_list": spec.get("allow", [])}
        elif t == "keyword_preset":
            meta = {"presets": [PRESETS[p] for p in spec["presets"] if p in PRESETS], "allow_list": spec.get("allow", [])}
        elif t == "mention_spam":
            meta = {"mention_total_limit": spec["mention_total_limit"],
                    "mention_raid_protection_enabled": bool(spec.get("mention_raid_protection"))}
        exempt_roles = [self.role_ids[r] for r in am.get("exempt_roles", []) if r in self.role_ids]
        exempt_channels = [self.channel_id(c) for c in spec.get("exempt_channels", []) if self.channel_id(c)]
        return {"name": spec["name"], "event_type": 2 if t == "member_profile" else 1, "trigger_type": AUTOMOD_TRIGGER[t],
                "trigger_metadata": meta, "actions": actions, "enabled": True,
                "exempt_roles": sorted(exempt_roles), "exempt_channels": sorted(exempt_channels)}

    def sync_automod(self) -> None:
        current = self._get(f"/guilds/{self.gid}/auto-moderation/rules") or []
        for spec in self.cfg.raw.get("automod", {}).get("rules", []):
            body = self._automod_body(spec)
            cur = next((r for r in current if r["name"] == spec["name"]), None)
            if cur is None:
                # Discord allows only one rule per non-keyword trigger type.
                clash = next((r for r in current if r["trigger_type"] == body["trigger_type"]
                              and body["trigger_type"] != 1), None)
                if clash:
                    self.report.add("warn", f"automod {spec['name']}",
                                    f"an existing rule {clash['name']!r} already uses this trigger type; left unchanged")
                    continue
                try:
                    self._write("POST", f"/guilds/{self.gid}/auto-moderation/rules", body, kind="create",
                                target=f"automod {spec['name']}")
                except DiscordHTTPError as exc:
                    if exc.status not in (400, 403):
                        raise
                    self.report.add("warn", f"automod {spec['name']}", f"Discord refused ({exc.status}); retried on the next run "
                                    "(member-profile rules need a Community server)")
                continue
            patch = {k: v for k, v in body.items() if k not in ("trigger_type",) and self._norm(cur.get(k)) != self._norm(v)}
            if patch:
                self._write("PATCH", f"/guilds/{self.gid}/auto-moderation/rules/{cur['id']}", patch,
                            kind="update", target=f"automod {spec['name']}", detail=", ".join(sorted(patch)))

    @staticmethod
    def _norm(v):
        if isinstance(v, list):
            return sorted(json.dumps(Provisioner._norm(x), sort_keys=True) for x in v)
        if isinstance(v, dict):
            return {k: Provisioner._norm(x) for k, x in v.items() if x not in (None, [], {})}
        return v

    # ------------------------------------------------------------------ welcome + onboarding
    def sync_welcome_screen(self) -> None:
        ws = self.cfg.raw.get("welcome_screen")
        if not ws:
            return
        if not self.community and not self.dry:
            self.report.add("warn", "welcome screen", "needs a Community server; skipped")
            return
        body = {"enabled": True, "description": ws["description"][:140],
                "welcome_channels": [{"channel_id": self.channel_id(w["channel"]), "description": w["description"][:42],
                                      "emoji_id": None, "emoji_name": w["emoji"]} for w in ws["channels"][:5]]}
        cur = self._safe_get(f"/guilds/{self.gid}/welcome-screen") if self.community else {}
        cur_norm = {"enabled": cur.get("enabled", bool(cur.get("welcome_channels"))) if isinstance(cur, dict) else False,
                    "description": cur.get("description") if isinstance(cur, dict) else None,
                    "welcome_channels": [{k: w.get(k) for k in ("channel_id", "description", "emoji_id", "emoji_name")}
                                         for w in (cur.get("welcome_channels", []) if isinstance(cur, dict) else [])]}
        if cur_norm != body:
            self._write("PATCH", f"/guilds/{self.gid}/welcome-screen", body, kind="update", target="welcome screen")

    def sync_onboarding(self) -> None:
        ob = self.cfg.raw.get("onboarding")
        if not ob:
            return
        if not self.community and not self.dry:
            self.report.add("warn", "onboarding", "needs a Community server; skipped")
            return
        cur = self._safe_get(f"/guilds/{self.gid}/onboarding") if self.community else {}
        cur = cur if isinstance(cur, dict) and "prompts" in cur else {"prompts": [], "default_channel_ids": [], "enabled": False, "mode": 0}
        seq = iter(range(1, 10_000))

        def snowflake() -> str:
            # Client-generated ids for new prompts/options (Discord expects snowflakes).
            ms = int(dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc).timestamp() * 1000) - 1420070400000
            return str((ms << 22) + next(seq))

        prompts = []
        for p in ob["prompts"]:
            cur_p = next((c for c in cur["prompts"] if c["title"] == p["title"]), None)
            options = []
            for o in p["options"]:
                cur_o = next((c for c in (cur_p or {}).get("options", []) if c["title"] == o["title"]), None)
                options.append({
                    "id": cur_o["id"] if cur_o else snowflake(),
                    "title": o["title"], "description": o.get("description"),
                    "emoji_name": o.get("emoji"), "emoji_id": None, "emoji_animated": False,
                    "role_ids": sorted(self.role_ids[r] for r in o.get("roles", []) if r in self.role_ids),
                    "channel_ids": sorted(c for c in (self.channel_id(n) for n in o.get("channels", [])) if c),
                })
            prompts.append({"id": cur_p["id"] if cur_p else snowflake(), "type": 0, "title": p["title"],
                            "options": options, "single_select": p.get("single_select", False),
                            "required": p.get("required", False), "in_onboarding": p.get("in_onboarding", True)})
        body = {"prompts": prompts, "enabled": bool(ob.get("enabled")), "mode": ob.get("mode", 0),
                "default_channel_ids": sorted(c for c in (self.channel_id(n) for n in ob["default_channels"]) if c)}

        def norm(o):
            return {"enabled": o.get("enabled"), "mode": o.get("mode", 0),
                    "default_channel_ids": sorted(o.get("default_channel_ids", [])),
                    "prompts": [(p["title"], p.get("single_select"), p.get("required"), p.get("in_onboarding"),
                                 [(x["title"], (x.get("emoji") or {}).get("name") if "emoji" in x else x.get("emoji_name"),
                                   sorted(x.get("role_ids", [])), sorted(x.get("channel_ids", []))) for x in p["options"]])
                                for p in o.get("prompts", [])]}
        if norm(cur) != norm(body):
            self._write("PUT", f"/guilds/{self.gid}/onboarding", body, kind="update", target="onboarding",
                        detail=f"{len(prompts)} prompts, {len(body['default_channel_ids'])} default channels")

    # ------------------------------------------------------------------ permanent invite
    def sync_invite(self) -> None:
        """Ensure one never-expiring, unlimited invite into the welcome channel exists."""
        cid = self.channel_id(self.cfg.raw.get("invite", {}).get("channel", "welcome"))
        if not cid or cid.startswith("dry-"):
            self._write("POST", f"/channels/{cid}/invites", {}, kind="create", target="permanent invite")
            return
        invites = self._safe_get(f"/guilds/{self.gid}/invites")
        invites = invites if isinstance(invites, list) else []
        perm = [i for i in invites if i.get("max_age") == 0 and i.get("max_uses") == 0 and not i.get("temporary")
                and (i.get("channel") or {}).get("id") == cid]
        if perm:
            self.invite_code = perm[0]["code"]
            return
        new = self._write("POST", f"/channels/{cid}/invites", {"max_age": 0, "max_uses": 0, "temporary": False, "unique": True},
                          kind="create", target="permanent invite", detail="never expires, unlimited uses")
        self.invite_code = new.get("code")

    # ------------------------------------------------------------------ messages
    def render_message(self, spec: dict) -> dict:
        if "intro" in spec:
            content = {"embeds": [{"title": spec["intro"]["t"], "description": spec["intro"]["d"], "color": "primary"}]}
            return E.build_message(spec["key"], content, resolver=lambda n: None)
        content = load_content(spec["file"])
        if spec["key"] == "faq":
            content = E.faq_embeds(content)
        elif spec["key"] == "known-issues":
            content = E.known_issue_embeds(content)
        elif content.get("source") == "status":
            content = E.status_embeds(load_status())
        def resolve(name: str):
            cid = self.channel_id(name)
            return None if (cid or "").startswith("dry-") else cid
        return E.build_message(spec["key"], content, resolver=resolve)

    def message_specs(self) -> list[dict]:
        specs = list(self.cfg.raw.get("messages", []))
        managed = {m["channel"] for m in specs}
        intros = load_content("channel_intros.yaml")
        for name, intro in intros.items():
            ch = self.cfg.channel(name)
            if ch and ch.enabled and ch.type in ("text", "announcement") and name not in managed:
                specs.append({"key": f"intro-{name}", "channel": name, "intro": intro})
        return specs

    def sync_messages(self) -> None:
        for spec in self.message_specs():
            cid = self.channel_id(spec["channel"])
            payload = self.render_message(spec)
            files = [ASSET_DIR / f for f in payload.pop("_files", [])]
            missing = [f for f in files if not f.exists()]
            if missing:
                self.report.add("warn", f"message {spec['key']}", f"missing assets {[m.name for m in missing]}; image omitted")
                files = []
                for e in payload["embeds"]:
                    e.pop("image", None)
                    e.pop("thumbnail", None)
            _, want_hash = E.find_marker(payload)
            if not cid or cid.startswith("dry-"):
                self._write("POST", f"/channels/{cid}/messages", payload, kind="create", target=f"message {spec['key']}",
                            detail=f"#{spec['channel']}")
                continue
            history = self._get(f"/channels/{cid}/messages", params={"limit": 50}) or []
            existing = None
            for m in history:
                mk = E.find_marker(m)
                if m.get("author", {}).get("id") == self.me["id"] and mk and mk[0] == spec["key"]:
                    existing = (m, mk[1])
                    break
            if existing is None:
                self._write("POST", f"/channels/{cid}/messages", payload, kind="create",
                            target=f"message {spec['key']}", detail=f"#{spec['channel']}", files=files or None)
            elif existing[1] != want_hash:
                if files:  # re-upload so attachment:// references resolve; replaces old attachments
                    payload["attachments"] = [{"id": i, "filename": f.name} for i, f in enumerate(files)]
                self._write("PATCH", f"/channels/{cid}/messages/{existing[0]['id']}", payload, kind="update",
                            target=f"message {spec['key']}", detail="content changed", files=files or None)

    # ------------------------------------------------------------------ report
    def report_unmanaged(self) -> None:
        wanted_roles = {r["name"] for r in self.cfg.roles} | {"@everyone"}
        for r in self.roles:
            if not r.get("managed") and r["name"] not in wanted_roles:
                self.report.add("skip", f"role {r['name']}", "not in config (left untouched)")
        wanted_ch = {c.name for c in self.cfg.channels} | {c.name for c in self.cfg.categories}
        for c in self.channels:
            if base_name(c["name"]) not in wanted_ch:
                self.report.add("skip", f"channel {c['name']}", "not in config (left untouched)")
