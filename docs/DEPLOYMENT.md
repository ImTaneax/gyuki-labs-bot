# Deployment

```bash
# on the host (Linux)
git clone <this repository> /opt/gyuki-labs-community && cd /opt/gyuki-labs-community/gyuki-labs-community
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env && chmod 600 .env     # put DISCORD_BOT_TOKEN in it (never commit)
.venv/bin/python -m pytest -q              # optional
sudo useradd -r gyuki && sudo chown -R gyuki data
sudo cp deploy/gyuki-bot.service /etc/systemd/system/ && sudo systemctl enable --now gyuki-bot
journalctl -u gyuki-bot -f                 # logs
```
Docker alternative: `docker build -t gyuki-bot . && docker run -d --restart=always --env-file .env -v gyuki-data:/app/data gyuki-bot`.
Restart: `sudo systemctl restart gyuki-bot`. Backup: `deploy/backup_db.sh` (cron). Do **not** set `DISCORD_API_BASE` on a normal host.
