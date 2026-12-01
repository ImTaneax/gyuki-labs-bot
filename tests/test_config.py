import copy

from glinfra import config
from glinfra.permissions import PRIVILEGED


def test_config_valid():
    cfg = config.load()
    assert config.validate(cfg) == []


def test_no_age_gate_anywhere():
    cfg = config.load()
    assert not any("18" in r["name"] for r in cfg.roles)
    casino = cfg.channel("casino-games")
    assert casino is not None
    viewers = {t for t, s in casino.overwrites.items() if "view_channel" in s.get("allow", [])}
    assert {"Arcade", "Minigames"} <= viewers


def test_self_assignable_roles_have_no_permissions():
    for r in config.load().roles:
        if r.get("self_assignable"):
            assert not r.get("permissions"), r["name"]


def test_staff_channels_hidden_and_strict():
    cfg = config.load()
    for c in cfg.channels:
        if c.category == "PRIVATE STAFF":
            assert not c.everyone_can_view(), c.name
    mod_logs = cfg.channel("moderation-logs")
    assert "Support Team" not in mod_logs.overwrites
    owner = cfg.channel("owner-panel")
    assert set(owner.overwrites) == {"@everyone", "@bot", "Administrator"}


def test_validator_catches_privileged_self_role():
    cfg = config.load()
    bad = copy.deepcopy(cfg)
    next(r for r in bad.roles if r["name"] == "NVIDIA RTX")["permissions"] = ["ban_members"]
    assert any("NVIDIA RTX" in p for p in config.validate(bad))


def test_everyone_not_privileged():
    assert not set(config.load().raw["everyone_permissions"]) & PRIVILEGED


def test_base_name():
    from glinfra.config import base_name
    assert base_name("👋・welcome") == "welcome"
    assert base_name("🎮 Gaming Lounge") == "Gaming Lounge"
    assert base_name("Gaming Room 1") == "Gaming Room 1"
    assert base_name("general") == "general"
    cfg = config.load()
    assert cfg.channel("welcome").display == "👋・welcome"
    assert cfg.channel("AFK").display == "💤 AFK"
