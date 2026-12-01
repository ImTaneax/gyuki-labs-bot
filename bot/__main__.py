"""Run the Gyuki Labs bot:  python -m bot"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from glinfra.envfile import load_env  # noqa: E402

load_env(ROOT / ".env")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for var in ("DISCORD_BOT_TOKEN", "DISCORD_GUILD_ID"):
        if not os.environ.get(var):
            raise SystemExit(f"{var} is not set (see docs/SETUP.md)")
    base = os.environ.get("DISCORD_API_BASE")
    if base:  # same override the provisioner uses (proxied environments)
        import discord.http
        discord.http.Route.BASE = base
    from bot.app import GyukiBot
    GyukiBot().run(os.environ["DISCORD_BOT_TOKEN"], log_handler=None)


if __name__ == "__main__":
    main()
