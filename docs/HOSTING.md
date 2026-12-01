# Hosting (budget 0 €)

The bot needs a permanent gateway connection (events: messages, joins, deletions). Serverless and GitHub Actions are
not suitable (and Actions must not be used as a bot host).

| Option | Cost | 24/7 | Notes |
|---|---|---|---|
| **Oracle Cloud Always Free** (Arm VM) | 0 € | yes | credit card needed for identity check at signup; idle instances can be reclaimed → keep the bot running |
| Spare always-on device (Raspberry Pi, old PC) | 0 € (power) | yes | simplest; same systemd unit or Docker |
| Free "bot hosts" / Render / Replit free | 0 € | **no** — sleep or limited | not recommended |
| Gaming laptop | 0 € | no | **not allowed**: disturbs benchmarks |

Resource use (measured in tests): idle bot < 100 MB RAM; unit limits in `deploy/gyuki-bot.service` (300 MB, 50 % CPU).
Without the bot running: AutoMod, permissions, onboarding, info channels and the invite keep working.
