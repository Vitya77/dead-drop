#!/usr/bin/env bash
set -euo pipefail

: "${BACKUP_PASSPHRASE:?Set BACKUP_PASSPHRASE}"
: "${RESTORE_CONFIRM:?Set RESTORE_CONFIRM=yes to replace the current database}"
[ "$RESTORE_CONFIRM" = "yes" ] || { echo "refusing: RESTORE_CONFIRM must be yes"; exit 1; }
DUMP="${1:?usage: restore.sh <dump.sql.gz.enc> <recovery.jsonl.enc>}"
EVIDENCE="${2:?usage: restore.sh <dump.sql.gz.enc> <recovery.jsonl.enc>}"
COMPOSE="${COMPOSE:-docker compose}"
DB_USER="${DB_USER:-deaddrop}"
DB_NAME="${DB_NAME:-deaddrop}"

decrypt() { openssl enc -d -aes-256-cbc -pbkdf2 -pass env:BACKUP_PASSPHRASE; }

$COMPOSE stop api worker beat
$COMPOSE exec -T postgres psql -U "$DB_USER" "$DB_NAME" -c 'DROP SCHEMA public CASCADE; CREATE SCHEMA public;'
decrypt < "$DUMP" | gunzip | $COMPOSE exec -T postgres psql -U "$DB_USER" "$DB_NAME" > /dev/null

decrypt < "$EVIDENCE" | $COMPOSE run --rm -T -e MAINTENANCE_MODE=1 api sh -c \
  'cat > /tmp/evidence.jsonl && python manage.py migrate --noinput && python manage.py reconcile_recovery --evidence /tmp/evidence.jsonl'

$COMPOSE start api worker beat
echo "restore finished; API and evaluation reopened after reconciliation"
