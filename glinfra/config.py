"""Load and validate the declarative server definition."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .permissions import FLAGS, PRIVILEGED, to_bits

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"

CHANNEL_TYPES = {"text": 0, "voice": 2, "category": 4, "announcement": 5, "stage": 13, "forum": 15, "media": 16}
COMMUNITY_ONLY_TYPES = {"announcement", "forum", "media", "stage"}
# Roles that always keep sight of role-gated channels so moderation still works.
GATED_STAFF_VIEW = ("Administrator", "Community Manager", "Head Moderator", "Moderator", "Trial Moderator")


class ConfigError(ValueError):
    pass


SEPARATORS = ("・", " ")


def base_name(name: str) -> str:
    """Strip an emoji prefix: '👋・welcome' -> 'welcome', '🎮 Gaming Lounge' -> 'Gaming Lounge'."""
    if "・" in name:
        return name.split("・", 1)[1]
    head, _, rest = name.partition(" ")
    if rest and head and not any(ch.isalnum() for ch in head):
        return rest
    return name


@dataclass
class Channel:
    name: str
    type: str
    category: str | None
    topic: str | None = None
    overwrites: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    tags: list[dict[str, Any]] = field(default_factory=list)
    user_limit: int | None = None
    enabled: bool = True
    emoji: str | None = None

    @property
    def display(self) -> str:
        """Name shown in Discord: emoji prefix + plain name (voice/stage use a space)."""
        if not self.emoji:
            return self.name
        return f"{self.emoji} {self.name}" if self.type in ("voice", "stage") else f"{self.emoji}・{self.name}"

    @property
    def type_id(self) -> int:
        return CHANNEL_TYPES[self.type]

    def everyone_can_view(self) -> bool:
        return "view_channel" not in self.overwrites.get("@everyone", {}).get("deny", [])


@dataclass
class ServerConfig:
    raw: dict[str, Any]
    roles: list[dict[str, Any]]
    categories: list[Channel]
    channels: list[Channel]

    @property
    def server(self) -> dict[str, Any]:
        return self.raw["server"]

    def role(self, name: str) -> dict[str, Any] | None:
        return next((r for r in self.roles if r["name"] == name), None)

    def channel(self, name: str) -> Channel | None:
        return next((c for c in self.channels if c.name == name), None)

    @property
    def enabled_channels(self) -> list[Channel]:
        return [c for c in self.channels if c.enabled]


def _merge(base: dict, extra: dict) -> dict:
    out: dict[str, dict[str, list[str]]] = {k: {kk: list(vv) for kk, vv in v.items()} for k, v in base.items()}
    for target, spec in extra.items():
        cur = out.setdefault(target, {})
        for kind in ("allow", "deny"):
            other = "deny" if kind == "allow" else "allow"
            for perm in spec.get(kind, []):
                if perm in cur.get(other, []):
                    cur[other].remove(perm)
                if perm not in cur.setdefault(kind, []):
                    cur[kind].append(perm)
    return out


def _visibility(roles: list[str]) -> dict:
    ow: dict[str, dict[str, list[str]]] = {"@everyone": {"deny": ["view_channel"]},
                                           "@bot": {"allow": ["view_channel"]}}
    for r in list(roles) + list(GATED_STAFF_VIEW):
        ow.setdefault(r, {"allow": ["view_channel"]})
    return ow


def load(path: Path | None = None) -> ServerConfig:
    path = path or CONFIG_DIR / "server.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    templates = raw.get("templates", {})

    def tpl(name: str | None) -> dict:
        if not name:
            return {}
        if name not in templates:
            raise ConfigError(f"unknown template {name!r}")
        return templates[name]

    categories: list[Channel] = []
    channels: list[Channel] = []
    for cat in raw["categories"]:
        cat_ow = _merge({}, tpl(cat.get("template")))
        if cat.get("visible_to"):
            cat_ow = _merge(cat_ow, _visibility(cat["visible_to"]))
        categories.append(Channel(name=cat["name"], type="category", category=None, overwrites=cat_ow))
        for ch in cat["channels"]:
            if ch.get("visible_to"):
                # A channel-level gate replaces the category gate, keeping the rest.
                base = {k: v for k, v in cat_ow.items() if k not in ("@everyone",) and k not in cat.get("visible_to", [])}
                base = _merge(base, {"@everyone": {kk: [p for p in vv if p != "view_channel"]
                                                  for kk, vv in cat_ow.get("@everyone", {}).items()}})
                ow = _merge(base, _visibility(ch["visible_to"]))
            else:
                ow = cat_ow
            t = tpl(ch.get("template"))
            if "view_channel" in t.get("@everyone", {}).get("deny", []):
                ow = _merge({}, t)  # an access template replaces the category's access list entirely
            else:
                ow = _merge(ow, t)
            channels.append(Channel(
                name=ch["name"], type=ch["type"], category=cat["name"], topic=ch.get("topic"),
                overwrites=ow, tags=ch.get("tags", []), user_limit=ch.get("user_limit"),
                enabled=ch.get("enabled", True), emoji=raw.get("channel_emojis", {}).get(ch["name"]),
            ))
    cfg = ServerConfig(raw=raw, roles=raw["roles"], categories=categories, channels=channels)
    problems = validate(cfg)
    if problems:
        raise ConfigError("invalid server config:\n  - " + "\n  - ".join(problems))
    return cfg


def load_content(name: str) -> dict[str, Any]:
    return yaml.safe_load((CONFIG_DIR / "content" / name).read_text(encoding="utf-8")) or {}


def load_status() -> dict[str, Any]:
    return yaml.safe_load((CONFIG_DIR / "project_status.yaml").read_text(encoding="utf-8"))


def load_bot_config() -> dict[str, Any]:
    return yaml.safe_load((CONFIG_DIR / "bot.yaml").read_text(encoding="utf-8"))


def validate(cfg: ServerConfig) -> list[str]:
    """Security and consistency lint. Returns a list of problems (empty = OK)."""
    p: list[str] = []
    role_names = [r["name"] for r in cfg.roles]
    for dup in {n for n in role_names if role_names.count(n) > 1}:
        p.append(f"duplicate role {dup!r}")
    ch_names = [c.name for c in cfg.channels] + [c.name for c in cfg.categories]
    for dup in {n for n in ch_names if ch_names.count(n) > 1}:
        p.append(f"duplicate channel/category name {dup!r}")

    for r in cfg.roles:
        perms = r.get("permissions", [])
        for perm in perms:
            if perm not in FLAGS:
                p.append(f"role {r['name']!r}: unknown permission {perm!r}")
        if "administrator" in perms and r["name"] != "Administrator":
            p.append(f"role {r['name']!r} must not have administrator")
        if r.get("self_assignable"):
            bad = set(perms)
            if bad:
                p.append(f"self-assignable role {r['name']!r} carries permissions {sorted(bad)}")
            if r.get("group") in ("staff", "testers", "recognition", "level"):
                p.append(f"role {r['name']!r} in group {r.get('group')!r} must not be self-assignable")
        if r.get("group") in ("level", "hardware", "notifications", "language", "fun"):
            if set(perms) & PRIVILEGED:
                p.append(f"role {r['name']!r} ({r['group']}) carries privileged permissions")
    for perm in cfg.raw.get("everyone_permissions", []):
        if perm in PRIVILEGED:
            p.append(f"@everyone must not have privileged permission {perm!r}")
        if perm not in FLAGS:
            p.append(f"@everyone: unknown permission {perm!r}")

    valid_targets = set(role_names) | {"@everyone", "@bot"}
    for c in cfg.categories + cfg.channels:
        if c.type != "category" and c.type not in CHANNEL_TYPES:
            p.append(f"channel {c.name!r}: unknown type {c.type!r}")
        for target, spec in c.overwrites.items():
            if target not in valid_targets:
                p.append(f"channel {c.name!r}: overwrite for unknown role {target!r}")
            for kind, perms in spec.items():
                for perm in perms:
                    if perm not in FLAGS:
                        p.append(f"channel {c.name!r}: unknown permission {perm!r}")
            role = cfg.role(target)
            if role and role.get("self_assignable"):
                granted = set(spec.get("allow", [])) & PRIVILEGED
                if granted:
                    p.append(f"channel {c.name!r}: self-assignable role {target!r} granted {sorted(granted)}")
            if target == "@everyone" and set(spec.get("allow", [])) & PRIVILEGED:
                p.append(f"channel {c.name!r}: @everyone granted privileged permissions")

    # Private staff areas must be hidden from @everyone.
    for c in cfg.channels:
        if c.category == "PRIVATE STAFF" and c.everyone_can_view():
            p.append(f"staff channel {c.name!r} is visible to @everyone")
    s = cfg.server
    for key in ("rules_channel", "public_updates_channel", "system_channel", "afk_channel", "safety_alerts_channel"):
        if s.get(key) and not cfg.channel(s[key]):
            p.append(f"server.{key} references unknown channel {s[key]!r}")
    if cfg.channel(s["rules_channel"]) and not cfg.channel(s["rules_channel"]).everyone_can_view():
        p.append("rules channel must be visible to @everyone")

    # Onboarding constraints.
    ob = cfg.raw.get("onboarding", {})
    defaults = ob.get("default_channels", [])
    if ob.get("enabled") and len(defaults) < 7:
        p.append("onboarding needs at least 7 default channels")
    for name in defaults:
        c = cfg.channel(name)
        if not c or not c.enabled:
            p.append(f"onboarding default channel {name!r} does not exist or is disabled")
        elif not c.everyone_can_view():
            p.append(f"onboarding default channel {name!r} is not visible to @everyone")
    if sum(1 for pr in ob.get("prompts", []) if pr.get("in_onboarding", True)) > 4:
        p.append("onboarding: Discord allows at most 4 questions with in_onboarding: true")
    for prompt in ob.get("prompts", []):
        for opt in prompt["options"]:
            for rn in opt.get("roles", []):
                role = cfg.role(rn)
                if not role:
                    p.append(f"onboarding option {opt['title']!r}: unknown role {rn!r}")
                elif not role.get("self_assignable"):
                    p.append(f"onboarding option {opt['title']!r} grants non-self-assignable role {rn!r}")
            for cn in opt.get("channels", []):
                c = cfg.channel(cn)
                if not c or not c.enabled:
                    p.append(f"onboarding option {opt['title']!r}: unknown/disabled channel {cn!r}")
                elif not c.everyone_can_view():
                    p.append(f"onboarding option {opt['title']!r}: channel {cn!r} is not public")
            if not opt.get("roles") and not opt.get("channels"):  # noqa: E501
                p.append(f"onboarding option {opt['title']!r} grants nothing")

    # AutoMod limits.
    rules = cfg.raw.get("automod", {}).get("rules", [])
    counts: dict[str, int] = {}
    for r in rules:
        counts[r["trigger"]] = counts.get(r["trigger"], 0) + 1
        for rx in r.get("regex", []):
            if "(?=" in rx or "(?!" in rx or "(?<" in rx:
                p.append(f"automod {r['name']!r}: lookaround is not supported by Discord (Rust regex)")
            if len(rx) > 260:
                p.append(f"automod {r['name']!r}: regex longer than 260 characters")
    limits = {"keyword": 6, "spam": 1, "keyword_preset": 1, "mention_spam": 1, "member_profile": 1}
    for trig, n in counts.items():
        if n > limits.get(trig, 0):
            p.append(f"automod: {n} rules of type {trig!r} (limit {limits.get(trig, 0)})")

    for m in cfg.raw.get("messages", []):
        if not cfg.channel(m["channel"]):
            p.append(f"message {m['key']!r}: unknown channel {m['channel']!r}")
        if not (CONFIG_DIR / "content" / m["file"]).exists():
            p.append(f"message {m['key']!r}: missing content file {m['file']!r}")
    for w in cfg.raw.get("welcome_screen", {}).get("channels", []):
        c = cfg.channel(w["channel"])
        if not c or not c.everyone_can_view():
            p.append(f"welcome screen channel {w['channel']!r} missing or not public")
    return p


def role_permission_bits(role: dict[str, Any]) -> int:
    return to_bits(role.get("permissions", []))
