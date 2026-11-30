#!/usr/bin/env bash
# Backup seluruh database ke ../backups/ dan hapus backup lebih dari 7 hari.
# Jalankan dari mana saja: bash deploy/backup-mysql.sh
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p backups

STAMP="$(date +%Y%m%d-%H%M%S)"
TARGET="backups/poetry-${STAMP}.sql"

docker compose exec -T mysql sh -c \
  'exec mysqldump --single-transaction --source-data=2 --all-databases -uroot -p"$MYSQL_ROOT_PASSWORD"' \
  > "$TARGET"

gzip -f "$TARGET"
find backups -name 'poetry-*.sql.gz' -mtime +7 -delete

echo "Backup selesai: ${TARGET}.gz"
