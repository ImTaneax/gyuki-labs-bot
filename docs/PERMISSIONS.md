# Permissions

- `@everyone`: read/write normal channels, threads, reactions, voice, app commands, polls. No privileged permission.
- Self-assignable roles (hardware, language, notifications, fun; see ROLE_HIERARCHY.md): **no permissions at all** — validated in `glinfra/config.py`
  and re-checked by the bot on every role-menu use.
- Level / recognition roles: cosmetic only.
- Staff roles: see `config/server.yaml`. Some permissions must be granted by the owner (see SETUP.md).
- Bot: `manage_guild, manage_roles, manage_channels, view_audit_log, moderate_members, manage_messages, manage_threads`
  and messaging permissions. **No Administrator, no Ban, no Manage Webhooks.**

Verified on the live server by `scripts/live_permission_tests.py` (see TEST_RESULTS.md).
