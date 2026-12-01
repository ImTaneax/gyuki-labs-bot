# Server state (live, verified 2026-12-01)

Server: **Gyuki Labs** (id 1577164396008837120) · Community mode **on** · permanent invite https://discord.gg/Yzxr2bhp4z

| Area | State | Verified how |
|---|---|---|
| Roles | 50 managed roles, ordered (bot > Founder > Administrator > staff > testers > recognition > members > self-roles) | API read-back, `provision.py` 0 changes |
| Channels | 80 channels in 10 categories, emoji names (`👋・welcome`), 10 forums | API read-back |
| Permissions | staff areas hidden, role-gated vendor/language/meme/arcade channels | `live_permission_tests.py` 39/39 |
| AutoMod | 7 rules (mention spam, spam, slurs/sexual, scam links, piracy/leaks, invites, impersonation names) | API read-back |
| Onboarding | enabled, 4 join questions + 4 under Channels & Roles, 12 default channels | API read-back |
| Welcome screen | 5 channels, Gyuki Labs text | API read-back |
| Info messages | 10 content embeds + ~45 channel intros, edited in place | API read-back, no duplicates after restart |
| Bot | 50 slash commands registered; ticket + role panels posted | live start, API read-back |
| Bot online 24/7 | **no** — runs only during test sessions (see HOSTING.md) | — |
| Media channels | screenshots/gameplay-clips are forums (media type unavailable on the API version this session can use) | — |

Restore everything from config: `python scripts/provision.py --apply` (never deletes; backups in `backups/`).
