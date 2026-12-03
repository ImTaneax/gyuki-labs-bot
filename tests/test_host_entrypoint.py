"""Regression checks for the root-file hosting entry point."""
from pathlib import Path
import runpy

import bot.__main__ as entry


def test_host_default_entry(monkeypatch):
    monkeypatch.delenv("DISCORD_BOT_TOKEN", raising=False)
    monkeypatch.delenv("DISCORD_GUILD_ID", raising=False)
    monkeypatch.setenv("DISCORD_TOKEN", "synthetic-token")
    seen = []
    import os
    monkeypatch.setattr(entry, "main", lambda: seen.append((
        os.environ["DISCORD_BOT_TOKEN"], os.environ["DISCORD_GUILD_ID"]
    )))
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "bot.py"), run_name="__main__")
    assert seen == [("synthetic-token", "1577164396008837120")]


def test_host_preserves_explicit_configuration(monkeypatch):
    monkeypatch.setenv("DISCORD_BOT_TOKEN", "explicit-synthetic-token")
    monkeypatch.setenv("DISCORD_TOKEN", "alias-synthetic-token")
    monkeypatch.setenv("DISCORD_GUILD_ID", "123")
    import os
    seen = []
    monkeypatch.setattr(entry, "main", lambda: seen.append((
        os.environ["DISCORD_BOT_TOKEN"], os.environ["DISCORD_GUILD_ID"]
    )))
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "bot.py"), run_name="__main__")
    assert seen == [("explicit-synthetic-token", "123")]
