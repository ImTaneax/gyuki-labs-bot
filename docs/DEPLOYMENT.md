# Secure deployment (one existing gateway only)

No permanent host is verified. Do not start a second gateway or use the gaming laptop.
Use a dedicated authorized Linux host with persistent storage. Oracle Always Free may be
suitable; availability and idle reclamation are not guaranteed. See
https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm .
Do not upgrade to paid resources or enter secrets into cloud-init/user-data.

## New host
Review deploy/oracle-cloud-init.sh and run on the new host with root privileges.
It installs code/dependencies, runs tests and offline provisioning, prepares a locked-down
service and an empty /etc/gyuki/bot.env (0600 root). It does not start the bot.
Select a reviewed passing commit before starting. Never store real tokens in Git, chat,
screenshots, shell arguments or cloud-init. With sudoedit /etc/gyuki/bot.env set
DISCORD_BOT_TOKEN and DISCORD_GUILD_ID privately. If the previous token exposure in
KNOWN_ISSUES.md is still unresolved, rotate it in Discord Developer Portal and update
the host and private community repository secret. Do not rotate a verified new token
again unnecessarily. Confirm previous gateway is stopped before starting this one.

sudo systemctl enable --now gyuki-bot
sudo systemctl is-active gyuki-bot
sudo journalctl -u gyuki-bot -n 40 --no-pager

Verify /botstatus and normal member interactions; no automatic role/channel apply.
Never share journal payloads without redaction.

## Existing host and updates
Do not run the new-host bootstrap over an existing installation. Inspect its actual
paths and timers, disable any old automatic pull/restart timer, and back up the database.
Preserve existing data and credentials. Use the reviewed service template or adapt paths
explicitly. Fetch a specific tested Git commit, install dependencies, run pytest and
offline provisioning before restart. Keep the prior commit and a verified pre-update
backup for rollback. Never auto-pull unreviewed public code. Do not overwrite another
running service or migrate schema without testing.

## Backups
Run deploy/backup_db.sh as gyuki from the chosen installation, for example daily
at 04:17 UTC using an authorized host scheduler. The script uses SQLite's online
backup, restricts permissions and checks integrity before expiring old local backups.
Restore only with gateway stopped; test on a separate copy first.
Backup storage contains member data. Keep access restricted, no public Git/cloud-init.
No host, timer, service or backup job was deployed by this repository change.

Docker alternative remains available but use one persistent private volume and an
owner-controlled secret store. Do not run both Docker and systemd instances.
