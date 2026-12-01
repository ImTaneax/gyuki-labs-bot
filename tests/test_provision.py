from glinfra import config
from glinfra.fake_discord import FakeDiscord
from glinfra.provision.engine import Provisioner


def run(api, dry=False, community=None):
    return Provisioner(config.load(), api, api.guild_id, dry_run=dry).run()


def test_full_run_then_idempotent():
    api = FakeDiscord()
    first = run(api)
    assert len(first.writes) > 100
    assert run(api).writes == []


def test_dry_run_writes_nothing():
    api = FakeDiscord()
    report = run(api, dry=True)
    assert report.writes
    assert not [c for c in api.calls if c[0] != "GET"]


def test_never_deletes_and_keeps_unmanaged():
    api = FakeDiscord()
    api.channels.append({"id": "999", "name": "my-own-channel", "type": 0, "position": 0, "permission_overwrites": []})
    api.roles.append({"id": "998", "name": "My Role", "permissions": "0", "position": 1, "color": 0,
                      "hoist": False, "mentionable": False, "managed": False})
    report = run(api)
    assert any(a.target == "channel my-own-channel" and a.kind == "skip" for a in report.actions)
    assert any(c["id"] == "999" for c in api.channels)
    assert not [c for c in api.calls if c[0] == "DELETE"]


def test_messages_edited_not_duplicated():
    api = FakeDiscord()
    run(api)
    rules = next(c for c in api.channels if c["name"].endswith("rules"))
    assert len(api.messages[rules["id"]]) == 1
    api.messages[rules["id"]][0]["embeds"][-1]["footer"]["text"] = "Gyuki Labs · gl:rules:000000000000"
    report = run(api)
    assert any(a.target == "message rules" and a.kind == "update" for a in report.writes)
    assert len(api.messages[rules["id"]]) == 1


def test_bot_cannot_grant_missing_permissions():
    api = FakeDiscord()
    report = run(api)  # fake bot role has no permissions
    assert any("owner must grant" in a.detail for a in report.warnings)
    admin = next(r for r in api.roles if r["name"] == "Administrator")
    assert admin["permissions"] == "0"
