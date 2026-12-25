#!/bin/sh
# Nightly backup: PostgreSQL dump, the DuckDB file and the saved reports. Run from cron on the VM:
#   15 6 * * *  /opt/midas-web/deploy/backup.sh >> /var/log/midas-backup.log 2>&1
# Set BACKUP_S3=s3://bucket/prefix to copy them off the machine (the instance role needs s3:PutObject).
set -eu
cd "$(dirname "$0")"
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT=${BACKUP_DIR:-/var/backups/midas}
mkdir -p "$OUT"
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' | gzip > "$OUT/postgres-$STAMP.sql.gz"
# Copy through the agent container; the file is read while no refresh is writing it at this hour.
docker compose exec -T agent tar -C /data/midas -cf - picks.duckdb reports predictions | gzip > "$OUT/midas-data-$STAMP.tar.gz"
find "$OUT" -type f -mtime +14 -delete
if [ -n "${BACKUP_S3:-}" ]; then
  aws s3 cp "$OUT/postgres-$STAMP.sql.gz" "$BACKUP_S3/"
  aws s3 cp "$OUT/midas-data-$STAMP.tar.gz" "$BACKUP_S3/"
fi
echo "backup $STAMP done"
