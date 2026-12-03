# Gyuki Labs — Community Infrastructure

[![Buy Me a Coffee](https://img.shields.io/badge/Buy%20Me%20a%20Coffee-FFDD00?style=for-the-badge&logo=buymeacoffee&logoColor=black)](https://buymeacoffee.com/stevenkalkk)

Voluntary support for Gyuki Labs development.

Everything that builds and runs the **Gyuki Labs** Discord server: the community
for [VIctory-RTX3050-4gb](https://github.com/ImTaneax/VIctory-RTX3050-4gb)
(fork of [VIctory](https://github.com/Marvisak/VIctory); credits stay with the original project).
Independent project — not affiliated with Rockstar Games or Take-Two Interactive.

**Invite (permanent):** https://discord.gg/Yzxr2bhp4z

| Part | Where |
|---|---|
| Server definition (roles, channels, permissions, AutoMod, onboarding) | `config/server.yaml` |
| Text of all info embeds | `config/content/*.yaml` |
| Verified project numbers (Road to 30 FPS) | `config/project_status.yaml` |
| Idempotent provisioner (dry-run, backup, never deletes) | `scripts/provision.py`, `glinfra/` |
| Gyuki Labs bot (tickets, bug reports, benchmarks, levels, arcade, security) | `bot/` |
| GitHub → Discord release/feed workflows for the VIctory repo | `ci/victory-repo-workflows/` |
| Brand assets from the official logo | `assets/` |

```bash
pip install -r requirements.txt
cp .env.example .env               # add the bot token, never commit .env
python scripts/provision.py --offline            # simulate on an empty guild
python scripts/provision.py                      # dry run against the real server
python scripts/provision.py --apply              # apply (backup first)
python scripts/live_permission_tests.py          # verify permissions on the live server
python -m bot                                    # run the bot
pytest -q                                        # unit tests
```

Docs: [setup](docs/SETUP.md) · [architecture](docs/SERVER_ARCHITECTURE.md) · [permissions](docs/PERMISSIONS.md) ·
[security](docs/SECURITY.md) · [bots](docs/BOT_REGISTRY.md) · [operations](docs/OPERATIONS.md) ·
[privacy](docs/PRIVACY.md) · [tests](docs/TEST_RESULTS.md) · [known issues](docs/KNOWN_ISSUES.md) ·
[next tasks](docs/NEXT_TASKS.md) · [handoff](docs/HANDOFF.md)
