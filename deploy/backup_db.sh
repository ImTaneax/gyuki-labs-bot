#!/bin/sh
# Daily SQLite backup (cron: 17 4 * * * /opt/gyuki-labs-community/deploy/backup_db.sh)
set -eu
cd "$(dirname "$0")/.."
mkdir -p backups
sqlite3 data/gyuki.sqlite3 ".backup 'backups/gyuki-$(date +%F).sqlite3'"
find backups -name 'gyuki-*.sqlite3' -mtime +14 -delete
