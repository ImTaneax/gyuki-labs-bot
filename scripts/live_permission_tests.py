#!/usr/bin/env python3
"""Read-only permission tests against the live guild (computes effective
permissions from roles + channel overwrites exactly as Discord does)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from glinfra.envfile import load_env  # noqa: E402

load_env(ROOT / ".env")
from glinfra import config  # noqa: E402
from glinfra.config import base_name  # noqa: E402
from glinfra.discord_rest import DiscordREST  # noqa: E402
from glinfra.permissions import FLAGS, PRIVILEGED, to_bits  # noqa: E402

V, S = FLAGS["view_channel"], FLAGS["send_messages"]
TESTS = [
    ("new member sees #general", [], "general", V, True),
    ("new member can write in #general", [], "general", S, True),
    ("new member sees #rules", [], "rules", V, True),
    ("new member cannot write in #rules", [], "rules", S, False),
    ("new member cannot write in #faq", [], "faq", S, False),
    ("new member does not see #staff-chat", [], "staff-chat", V, False),
    ("new member does not see #moderation-logs", [], "moderation-logs", V, False),
    ("new member does not see #owner-panel", [], "owner-panel", V, False),
    ("new member does not see #ticket-logs", [], "ticket-logs", V, False),
    ("hardware roles do not unlock #staff-chat", ["NVIDIA RTX", "4GB VRAM", "16GB RAM"], "staff-chat", V, False),
    ("level roles do not unlock #staff-chat", ["Veteran", "Active Member"], "staff-chat", V, False),
    ("Support Team sees #staff-chat", ["Support Team"], "staff-chat", V, True),
    ("Support Team does not see #moderation-logs", ["Support Team"], "moderation-logs", V, False),
    ("Support Team does not see #owner-panel", ["Support Team"], "owner-panel", V, False),
    ("Moderator sees #moderation-logs", ["Moderator"], "moderation-logs", V, True),
    ("Moderator sees #security-alerts", ["Moderator"], "security-alerts", V, True),
    ("Moderator does not see #owner-panel", ["Moderator"], "owner-panel", V, False),
    ("Developer sees #private-testing", ["Developer"], "private-testing", V, True),
    ("Trusted Tester sees #private-testing", ["Trusted Tester"], "private-testing", V, True),
    ("Beta Tester does not see #private-testing", ["Beta Tester"], "private-testing", V, False),
    ("no language role -> no #german", [], "german", V, False),
    ("Deutsch role -> #german", ["Deutsch"], "german", V, True),
    ("no arcade role -> no #arcade-chat", [], "arcade-chat", V, False),
    ("Arcade role -> #arcade-chat", ["Arcade"], "arcade-chat", V, True),
    ("Arcade role -> #casino-games (no age gate)", ["Arcade"], "casino-games", V, True),
    ("Minigames role -> #casino-games", ["Minigames"], "casino-games", V, True),
    ("no GPU role -> no #nvidia-testing", [], "nvidia-testing", V, False),
    ("NVIDIA RTX -> #nvidia-testing", ["NVIDIA RTX"], "nvidia-testing", V, True),
    ("NVIDIA RTX -> no #amd-testing", ["NVIDIA RTX"], "amd-testing", V, False),
    ("AMD Radeon -> #amd-testing", ["AMD Radeon"], "amd-testing", V, True),
    ("no Memes role -> no #memes", [], "memes", V, False),
    ("Memes role -> #memes", ["Memes"], "memes", V, True),
    ("Giveaways role -> #giveaways", ["Giveaways"], "giveaways", V, True),
    ("Security Team sees #security-alerts", ["Security Team"], "security-alerts", V, True),
    ("Head Moderator sees #moderation-logs", ["Head Moderator"], "moderation-logs", V, True),
    ("Head Moderator does not see #owner-panel", ["Head Moderator"], "owner-panel", V, False),
    ("member reads #experimental-testing", [], "experimental-testing", V, True),
    ("member cannot write #experimental-testing", [], "experimental-testing", S, False),
    ("Beta Tester writes #experimental-testing", ["Beta Tester"], "experimental-testing", S, True),
]


def main() -> int:
    gid = os.environ["DISCORD_GUILD_ID"]
    api = DiscordREST(os.environ["DISCORD_BOT_TOKEN"])
    roles = {r["id"]: r for r in api.request("GET", f"/guilds/{gid}/roles")}
    by_name = {r["name"]: r["id"] for r in roles.values() if not r.get("managed")}
    chans = [c for c in api.request("GET", f"/guilds/{gid}/channels") if c["type"] != 4]

    def effective(names: list[str], ch: dict) -> int:
        ids = [by_name[n] for n in names]
        p = int(roles[gid]["permissions"])
        for i in ids:
            p |= int(roles[i]["permissions"])
        if p & FLAGS["administrator"]:
            return (1 << 53) - 1
        ows = {o["id"]: o for o in ch.get("permission_overwrites", [])}
        if gid in ows:
            p = (p & ~int(ows[gid]["deny"])) | int(ows[gid]["allow"])
        allow = deny = 0
        for i in ids:
            if i in ows:
                allow |= int(ows[i]["allow"])
                deny |= int(ows[i]["deny"])
        return (p & ~deny) | allow

    passed = 0
    for name, role_names, chan, bit, expected in TESTS:
        ch = next((c for c in chans if base_name(c["name"]) == chan), None)
        if ch is None:
            print(f"SKIP {name} (#{chan} missing)")
            continue
        ok = bool(effective(role_names, ch) & bit) == expected
        passed += ok
        print(("PASS " if ok else "FAIL ") + name)
    cfg = config.load()
    priv = to_bits(PRIVILEGED)
    leaks = [r["name"] for r in cfg.roles if r.get("group") not in ("staff",) and r["name"] in by_name
             and int(roles[by_name[r["name"]]]["permissions"]) & priv]
    print("non-staff roles with privileged permissions:", leaks or "none")
    print("@everyone privileged:", bool(int(roles[gid]["permissions"]) & priv))
    print(f"{passed}/{len(TESTS)} passed")
    return 0 if passed == len(TESTS) and not leaks else 1


if __name__ == "__main__":
    raise SystemExit(main())
