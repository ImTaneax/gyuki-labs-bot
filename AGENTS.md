# Agent instructions — Gyuki Labs community infrastructure

- Brand: **Gyuki Labs** (community). **VIctory** is the technical project; always keep its upstream credits.
- Never commit secrets. The bot token lives only in `.env` (git-ignored) or a secret store.
- All server changes go through `config/` + `scripts/provision.py`. Always dry-run first; the provisioner never deletes.
  Deleting anything on the live server requires the owner's explicit request.
- Only post verified facts: project numbers come from `config/project_status.yaml` (source = bench/nightlog.md / README of the project).
  Never invent FPS, percentages or dates.
- The bot has no Administrator permission by design. Do not add it.
- After changes: `pytest -q`, `python scripts/provision.py --offline`, then live: dry run → apply → `scripts/live_permission_tests.py`.
- Keep this work separate from the porting project; never run bots/browsers on the owner's gaming laptop during benchmarks.
