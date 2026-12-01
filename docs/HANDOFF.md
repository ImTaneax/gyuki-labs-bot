# Handoff
Read in this order: SERVER_STATE.md → BOT_REGISTRY.md → SECURITY.md → AUTOMATIONS.md → KNOWN_ISSUES.md → NEXT_TASKS.md.
Workflow for any change: edit `config/` or `bot/` → `pytest -q` → `python scripts/provision.py --offline` →
dry run → `--apply` → `python scripts/live_permission_tests.py` → update docs → commit.
