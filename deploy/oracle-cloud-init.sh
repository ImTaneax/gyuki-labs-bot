#!/bin/bash
# Non-secret bootstrap only; no bot starts and no automatic updater.
# Review the script before running it on a new authorized free Linux VM.
set -euo pipefail
umask 027
APP=/opt/gyuki-labs-community
REPO=https://github.com/ImTaneax/gyuki-labs-bot.git
if command -v apt-get >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y git sqlite3 python3 python3-venv python3-pip
  PY=python3
elif command -v dnf >/dev/null 2>&1; then
  dnf install -y git sqlite python3.11 python3.11-pip
  PY=python3.11
else
  echo "Unsupported Linux distribution" >&2; exit 1
fi
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'
id gyuki >/dev/null 2>&1 || useradd --system --user-group --home-dir /nonexistent --shell /usr/sbin/nologin gyuki
[ ! -e "$APP/.env" ] || { echo "Existing deployment: use documented migration, refusing overwrite" >&2; exit 1; }
[ -d "$APP/.git" ] || git clone "$REPO" "$APP"
# Initial checkout only. Subsequent code updates must use a reviewed passing commit.
"$PY" -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -r "$APP/requirements.txt" pytest
(cd "$APP" && "$APP/.venv/bin/python" -m pytest -q && "$APP/.venv/bin/python" scripts/provision.py --offline)
install -d -m 0700 -o gyuki -g gyuki "$APP/data" "$APP/backups"
install -d -m 0700 -o root -g root /etc/gyuki
if [ ! -e /etc/gyuki/bot.env ]; then
  install -m 0600 /dev/null /etc/gyuki/bot.env
  printf 'DISCORD_BOT_TOKEN=\nDISCORD_GUILD_ID=\n' > /etc/gyuki/bot.env
fi
install -m 0644 "$APP/deploy/gyuki-bot.service" /etc/systemd/system/gyuki-bot.service
systemctl daemon-reload
echo "Bootstrap complete. Configure secrets locally as root, confirm single gateway, then enable service manually."
