# Operations

- Change server: edit `config/`, then `python scripts/provision.py` (dry run) → `--apply` → `python scripts/live_permission_tests.py`.
- Update project numbers: edit `config/project_status.yaml` with the source commit, re-run the provisioner (updates #development-progress
  and `/status`).
- Add an FAQ/known issue: edit `config/content/faq.yaml` / `known_issues.yaml`, re-run the provisioner.
- Bot host: any always-on Linux box. `deploy/gyuki-bot.service` (systemd) or `Dockerfile`. Data in `data/gyuki.sqlite3`;
  back up daily with `deploy/backup_db.sh`.
- Health: `/botstatus` (staff), daily status post in `#bot-status`, errors are posted there too.
- Restore server layout: `python scripts/provision.py --apply` recreates missing roles/channels/messages from config.
