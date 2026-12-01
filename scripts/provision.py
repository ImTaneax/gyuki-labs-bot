#!/usr/bin/env python3
"""Provision a Discord guild from config/server.yaml.

  python scripts/provision.py --offline            # preview against an empty in-memory guild
  python scripts/provision.py --guild ID           # dry run against the real guild (read-only)
  python scripts/provision.py --guild ID --apply   # make the changes (backup first)

The bot token is read from the DISCORD_BOT_TOKEN environment variable (or a
local, git-ignored .env file). It is never printed or written anywhere.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from glinfra import config  # noqa: E402
from glinfra.envfile import load_env  # noqa: E402
from glinfra.provision.engine import Provisioner  # noqa: E402

STEPS = ["roles", "channels", "community", "automod", "welcome", "onboarding", "settings", "invite", "messages"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--guild", help="guild (server) id; default: DISCORD_GUILD_ID")
    ap.add_argument("--apply", action="store_true", help="perform the changes (default is a dry run)")
    ap.add_argument("--offline", action="store_true", help="simulate on an empty in-memory guild, no network")
    ap.add_argument("--only", help=f"comma-separated subset of steps: {','.join(STEPS)}")
    ap.add_argument("--json", help="write the action list as JSON to this file")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(message)s")

    cfg = config.load()
    only = set(args.only.split(",")) if args.only else None
    if only and not only <= set(STEPS):
        ap.error(f"unknown step(s): {sorted(only - set(STEPS))}")

    if args.offline:
        from glinfra.fake_discord import FakeDiscord
        api = FakeDiscord()
        guild_id, dry = api.guild_id, False
        mode = "OFFLINE SIMULATION (empty in-memory guild, nothing is sent to Discord)"
    else:
        load_env(ROOT / ".env")
        token = os.environ.get("DISCORD_BOT_TOKEN", "")
        guild_id = args.guild or os.environ.get("DISCORD_GUILD_ID", "")
        if not token or not guild_id:
            print("DISCORD_BOT_TOKEN and a guild id are required (see docs/SETUP.md).", file=sys.stderr)
            return 2
        from glinfra.discord_rest import DiscordREST
        api = DiscordREST(token)
        dry = not args.apply
        mode = "DRY RUN (read-only)" if dry else "APPLY"

    print(f"== Gyuki Labs provisioning: {mode}")
    prov = Provisioner(cfg, api, guild_id, dry_run=dry, backup_dir=None if args.offline else ROOT / "backups", only=only)
    try:
        report = prov.run()
    finally:
        api.close()
    for a in report.actions:
        if a.kind != "skip" or args.verbose:
            print(a)
    print(f"== {len(report.writes)} change(s){' would be made' if dry else ''}, "
          f"{len(report.warnings)} warning(s), {sum(a.kind == 'skip' for a in report.actions)} unmanaged object(s) left untouched")
    if getattr(prov, "invite_code", None):
        print(f"== permanent invite: https://discord.gg/{prov.invite_code}")
    if args.json:
        Path(args.json).write_text(json.dumps([a.__dict__ for a in report.actions], indent=2), encoding="utf-8")
    if args.offline:
        # Prove idempotency on the simulated guild.
        second = Provisioner(cfg, api, guild_id, dry_run=False, only=only).run()
        print(f"== idempotency check: second run made {len(second.writes)} change(s)")
        for a in second.writes:
            print("   ", a)
        return 1 if second.writes else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
