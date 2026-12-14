#!/usr/bin/env bash
set -euo pipefail

: "${BACKUP_PASSPHRASE:?Set BACKUP_PASSPHRASE; backups are always encrypted}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
COMPOSE="${COMPOSE:-docker compose}"
DB_USER="${DB_USER:-deaddrop}"
DB_NAME="${DB_NAME:-deaddrop}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP="$BACKUP_DIR/deaddrop-$STAMP.sql.gz.enc"
EVIDENCE="$BACKUP_DIR/recovery-$STAMP.jsonl.enc"

encrypt() { openssl enc -aes-256-cbc -pbkdf2 -salt -pass env:BACKUP_PASSPHRASE; }
decrypt() { openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE; }

mkdir -p "$BACKUP_DIR"
$COMPOSE exec -T postgres pg_dump -U "$DB_USER" "$DB_NAME" | gzip | encrypt > "$DUMP"
$COMPOSE exec -T api python manage.py export_recovery | encrypt > "$EVIDENCE"

decrypt < "$DUMP" | gzip -t
decrypt < "$EVIDENCE" > /dev/null

if [ -n "${BACKUP_UPLOAD_CMD:-}" ]; then
  BACKUP_FILE="$DUMP" bash -c "$BACKUP_UPLOAD_CMD"
  BACKUP_FILE="$EVIDENCE" bash -c "$BACKUP_UPLOAD_CMD"
fi

find "$BACKUP_DIR" -name 'deaddrop-*.enc' -mtime +30 -delete
find "$BACKUP_DIR" -name 'recovery-*.enc' -mtime +90 -delete

$COMPOSE exec -T api python manage.py record_backup
echo "backup ok: $DUMP"
