"""Compatibility entry point for hosts that start the root bot.py file.

The normal entry point remains python -m bot. This wrapper is specific to
the Gyuki Labs deployment and does not provision Discord channels or roles.
"""
from __future__ import annotations

import os

from bot.__main__ import main

GYUKI_GUILD_ID = "1577164396008837120"


def hosted_main() -> None:
    # FadeHost supplies DISCORD_TOKEN. Preserve explicitly configured values.
    if not os.environ.get("DISCORD_BOT_TOKEN") and os.environ.get("DISCORD_TOKEN"):
        os.environ["DISCORD_BOT_TOKEN"] = os.environ["DISCORD_TOKEN"]
    # This repository is dedicated to the existing Gyuki Labs guild.
    if not os.environ.get("DISCORD_GUILD_ID"):
        os.environ["DISCORD_GUILD_ID"] = GYUKI_GUILD_ID
    main()


if __name__ == "__main__":
    hosted_main()
