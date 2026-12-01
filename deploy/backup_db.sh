#!/bin/sh
# Run as gyuki; never copy live SQLite WAL files directly.
set -eu
umask 077
cd "$(dirname "$0")/.."
mkdir -p backups
chmod 700 backups
[ -f data/gyuki.sqlite3 ] || { echo "Database missing; no backup made" >&2; exit 1; }
target="backups/gyuki-$(date -u +%Y-%m-%dT%H%M%SZ).sqlite3"
tmp=$(mktemp backups/.gyuki-backup.XXXXXXXX)
trap 'rm -f "$tmp"' EXIT HUP INT TERM
sqlite3 data/gyuki.sqlite3 ".backup '$tmp'"
[ "$(sqlite3 "$tmp" 'PRAGMA integrity_check;')" = "ok" ] || { echo "Backup integrity check failed" >&2; exit 1; }
[ ! -e "$target" ] || { echo "Backup target already exists" >&2; exit 1; }
mv "$tmp" "$target"
find backups -type f -name 'gyuki-*.sqlite3' -mtime +14 -delete
echo "SQLite backup verified"
