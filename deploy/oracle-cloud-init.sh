#!/bin/bash
# Gyuki Labs bot — one-shot installer for an Oracle Cloud "Always Free" VM (Oracle Linux 8/9 or Ubuntu).
# Paste this whole file into: Create instance → Show advanced options → Management → "Paste cloud-init script".
# Replace PASTE_BOT_TOKEN_HERE with the bot token (only here, nowhere else).
set -euo pipefail
if [ "${BOT_TOKEN:-PASTE_BOT_TOKEN_HERE}" = "PASTE_BOT_TOKEN_HERE" ] && [ -z "${BOT_TOKEN:-}" ]; then :; fi
BOT_TOKEN="${BOT_TOKEN:-PASTE_BOT_TOKEN_HERE}"
GUILD_ID="1577164396008837120"
REPO="https://github.com/ImTaneax/gyuki-labs-bot"
APP=/opt/gyuki/app

if command -v dnf >/dev/null 2>&1; then          # Oracle Linux / RHEL family
  dnf install -y git sqlite python3.11 python3.11-pip || dnf install -y git sqlite python3 python3-pip
  PY=$(command -v python3.11 || command -v python3)
else                                             # Ubuntu / Debian
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -y
  apt-get install -y python3-venv python3-pip git sqlite3
  PY=$(command -v python3)
fi
id gyuki >/dev/null 2>&1 || useradd -r -m -d /opt/gyuki -s /sbin/nologin gyuki
[ -d "$APP/.git" ] || git clone --depth 1 "$REPO" "$APP"
git config --system --add safe.directory "$APP"
"$PY" -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"
mkdir -p "$APP/data" "$APP/backups"
umask 077
printf 'DISCORD_BOT_TOKEN=%s\nDISCORD_GUILD_ID=%s\n' "$BOT_TOKEN" "$GUILD_ID" > "$APP/.env"
chown -R gyuki:gyuki /opt/gyuki

cat > /etc/systemd/system/gyuki-bot.service <<UNIT
[Unit]
Description=Gyuki Labs Discord bot
After=network-online.target
Wants=network-online.target
[Service]
User=gyuki
WorkingDirectory=$APP
ExecStart=$APP/.venv/bin/python -m bot
Restart=always
RestartSec=10
NoNewPrivileges=true
MemoryMax=400M
[Install]
WantedBy=multi-user.target
UNIT

# Auto-update: pull new code every 15 minutes and restart only if something changed.
cat > /usr/local/bin/gyuki-update <<'UPD'
#!/bin/bash
set -e
cd /opt/gyuki/app
before=$(git rev-parse HEAD)
sudo -u gyuki git pull -q --ff-only
after=$(git rev-parse HEAD)
if [ "$before" != "$after" ]; then
  sudo -u gyuki .venv/bin/pip install -q -r requirements.txt
  systemctl restart gyuki-bot
fi
UPD
chmod +x /usr/local/bin/gyuki-update
cat > /etc/systemd/system/gyuki-update.service <<'UNIT'
[Unit]
Description=Update Gyuki Labs bot
[Service]
Type=oneshot
ExecStart=/usr/local/bin/gyuki-update
UNIT
cat > /etc/systemd/system/gyuki-update.timer <<'UNIT'
[Unit]
Description=Update Gyuki Labs bot every 15 minutes
[Timer]
OnBootSec=5min
OnUnitActiveSec=15min
[Install]
WantedBy=timers.target
UNIT
# Daily database backup, 14 days kept.
echo '17 4 * * * gyuki cd /opt/gyuki/app && sqlite3 data/gyuki.sqlite3 ".backup backups/gyuki-$(date +\%F).sqlite3" && find backups -name "gyuki-*.sqlite3" -mtime +14 -delete' > /etc/cron.d/gyuki-backup

systemctl daemon-reload
systemctl enable --now gyuki-bot gyuki-update.timer
