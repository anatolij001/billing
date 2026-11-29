#!/usr/bin/env bash
# Ежедневный дамп базы billing в staging, откуда его забирает restic облака.
set -euo pipefail

STAGING=${STAGING:-/srv/backup/staging}
KEEP_DAYS=${KEEP_DAYS:-14}

mkdir -p "$STAGING"
docker exec cloud-db sh -lc 'pg_dump -Fc -U "$POSTGRES_USER" billing' \
    > "$STAGING/billing-$(date +%F).dump"
find "$STAGING" -name 'billing-*.dump' -mtime +"$KEEP_DAYS" -delete
