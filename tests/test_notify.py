import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("notify", Path(__file__).parent.parent / "ci/victory-repo-workflows/discord_notify.py")
N = importlib.util.module_from_spec(spec)
spec.loader.exec_module(N)

REL = {"tag_name": "v0.2.0", "name": "v0.2.0", "html_url": "https://github.com/x/y/releases/tag/v0.2.0",
       "published_at": "2026-12-01T00:00:00Z", "prerelease": False, "draft": False,
       "body": "Faster world streaming.\n\n## Improvements\n- less RAM @everyone\n## Fixed\n- black faces\n"
               "## Measured\n- 8.3 -> 9.1 fps median\n## Known issues\n- RAM bound\n\nvictory.exe SHA-256: " + "ab" * 32}


def test_release_payload():
    p = N.release_payload(REL)
    e = p["embeds"][0]
    names = [f["name"] for f in e["fields"]]
    assert names[:4] == ["Improvements", "Fixed", "Measured performance", "Known limitations"]
    assert "SHA-256" in names
    assert "@everyone" not in json.dumps(p)
    assert p["allowed_mentions"]["parse"] == []


def test_experimental_and_duplicates_skipped(tmp_path, capsys, monkeypatch):
    assert N.is_experimental({**REL, "prerelease": True})
    assert N.is_experimental({**REL, "tag_name": "v0.3.0-nightly"})
    assert not N.is_experimental(REL)
    ev = tmp_path / "ev.json"
    ev.write_text(json.dumps({"release": REL}))
    state = tmp_path / "state.txt"
    state.write_text("v0.2.0\n")
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://invalid.example/webhook")
    assert N.main(["release", "--event", str(ev), "--state-file", str(state)]) == 0
    assert "already announced" in capsys.readouterr().out


def test_issue_filtering():
    base = {"issue": {"number": 1, "title": "t", "html_url": "u", "labels": [], "body": "b"}}
    assert N.issue_payload({**base, "action": "opened"})
    assert N.issue_payload({**base, "action": "closed"}) is None
    imp = {"issue": {**base["issue"], "labels": [{"name": "important"}]}, "action": "closed"}
    assert N.issue_payload(imp)
