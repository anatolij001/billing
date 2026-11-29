#!/usr/bin/env bash
# Месячная проверка восстановления: последний дамп billing из restic разворачивается
# во временную базу, считаются строки, база удаляется.
set -euo pipefail

REPO=${REPO:-/srv/backup/restic-cloud}
TMP=${TMP:-/tmp/billing-restore-check}
DB=${DB:-billing_restore_check}

rm -rf "$TMP"

# shellcheck disable=SC2016  # "$POSTGRES_USER" раскрывается внутри контейнера
RESTIC_PASSWORD_FILE=/etc/restic/password restic -r "$REPO" restore latest \
    --target "$TMP" --include '/srv/backup/staging/billing-*.dump' >/dev/null

DUMP=$(find "$TMP" -name 'billing-*.dump' | head -1)
if [ -z "$DUMP" ]; then
    echo "в последнем снимке нет дампа billing" >&2
    exit 1
fi

docker exec -i cloud-db sh -lc 'dropdb --if-exists -U "$POSTGRES_USER" '"$DB"
docker exec -i cloud-db sh -lc 'createdb -U "$POSTGRES_USER" '"$DB"
docker exec -i cloud-db sh -lc \
    'pg_restore -U "$POSTGRES_USER" -d '"$DB"' --no-owner --no-privileges' < "$DUMP"
docker exec -i cloud-db sh -lc \
    'psql -U "$POSTGRES_USER" -d '"$DB"' -tAc "SELECT count(*) FROM accruals; SELECT count(*) FROM taxes;"'
docker exec -i cloud-db sh -lc 'dropdb -U "$POSTGRES_USER" '"$DB"
rm -rf "$TMP"
echo "restore-check ok"
