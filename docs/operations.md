# Dead Drop: Operations

Runbook for the code-level operational features. It does not claim that any monitoring, backup or availability target has been verified on a deployed environment; those remain Planned / Not collected as stated in the [SRS](srs.md) and the [Monitoring & Alerting Model](monitoring-alerting-model.md).

## HTTPS deployment profile

`docker-compose.deploy.yml` adds a Caddy proxy that terminates TLS and redirects HTTP to HTTPS, stops publishing the API port, and turns on `COOKIE_SECURE` and `TRUST_PROXY`.

```bash
DOMAIN=deaddrop.example docker compose -f docker-compose.yml -f docker-compose.deploy.yml up -d --build
```

Set real SMTP values (`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS=1`), a strong `DJANGO_SECRET_KEY`, a non-default `DB_PASSWORD` and `ALLOWED_ORIGINS` for the public frontend origin. Placing the frontend on Vercel, the database on Supabase and the backend on an OCI VM is provisioning work that needs the team's accounts and is not scripted here.

## Operational status

`GET /api/v1/ops/status` is a read-only endpoint for external monitoring. It answers 404 unless `OPS_TOKEN` is set and sent in the `X-Ops-Token` header. It reports the last evaluation and outbox pass, oldest due email age, failed email count, backup age and booleans `healthy.evaluation` (pass within 60 s) and `healthy.backup` (within 24 h). It never contains capsule data.

`scripts/synthetic_check.py` performs one availability sample (authenticated read plus scheduler progress) and exits non-zero when the sample counts as unavailable. Run it once per minute from an external scheduler with `BASE_URL`, `OPS_TOKEN`, `CHECK_EMAIL` and `CHECK_PASSWORD`.

## Backup

`scripts/backup.sh` writes an AES-256 encrypted, gzip-compressed `pg_dump` and a separately encrypted export of the protected recovery records, verifies both decrypt, optionally uploads them through `BACKUP_UPLOAD_CMD` (`$BACKUP_FILE` is the file), deletes dumps older than 30 days and evidence older than 90 days, and records the backup heartbeat. `BACKUP_PASSPHRASE` is mandatory; keep it outside the repository and away from the backup location. Schedule it daily.

Recovery records are exported only when a backup runs, so a deletion or release committed after the last export is not covered by the evidence file. Treat that window as part of the 24-hour recovery-point limit.

## Restore

```bash
RESTORE_CONFIRM=yes BACKUP_PASSPHRASE=... scripts/restore.sh deaddrop-<stamp>.sql.gz.enc recovery-<stamp>.jsonl.enc
```

The script stops the API, worker and Beat, replaces the database, runs migrations and `manage.py reconcile_recovery --evidence ...` with `MAINTENANCE_MODE=1`, then restarts the services. Reconciliation re-applies capsule and account deletions and access removals, keeps known releases released without creating notices, and leaves a release whose data is absent absent so that access stays denied. Set `MAINTENANCE_MODE=1` manually to answer 503 on the API (health and ops stay open) and pause background work.

## Limits worth knowing

* API requests are limited to 120 per minute per account and 300 per minute per client address; credential endpoints have stricter limits.
* A single Beat process is expected. Duplicate schedulers are safe because evaluation and delivery are idempotent; there is no Redis lease.
