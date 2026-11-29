#!/usr/bin/env bash
# Идемпотентная подготовка /srv/billing: .env с секретами, роль и база в cloud-db.
# Секреты генерируются на месте и в вывод не попадают.
set -euo pipefail

APP_DIR=${APP_DIR:-/srv/billing}
ENV_FILE=$APP_DIR/.env

mkdir -p "$APP_DIR"

if [ ! -f "$ENV_FILE" ]; then
    DB_PASS=$(openssl rand -hex 24)
    SECRET=$(openssl rand -hex 32)
    ADMIN_PASS=$(openssl rand -base64 48 | tr -dc 'A-Za-z0-9' | head -c 24)
    umask 077
    {
        printf 'BILLING_DATABASE_URL=postgresql+psycopg://billing:%s@cloud-db:5432/billing\n' "$DB_PASS"
        printf 'BILLING_SECRET_KEY=%s\n' "$SECRET"
        printf 'BILLING_COOKIE_SECURE=1\n'
        printf 'BILLING_ENVIRONMENT=prod\n'
        printf 'BILLING_ADMIN_PASSWORD=%s\n' "$ADMIN_PASS"
    } > "$ENV_FILE"
    chmod 600 "$ENV_FILE"
    unset DB_PASS SECRET ADMIN_PASS
fi

DB_PASS=$(sed -n 's|^BILLING_DATABASE_URL=postgresql+psycopg://billing:\(.*\)@cloud-db:5432/billing$|\1|p' "$ENV_FILE")
if [ -z "$DB_PASS" ]; then
    echo "не разобрать BILLING_DATABASE_URL в $ENV_FILE" >&2
    exit 1
fi

{
    printf "SELECT 'CREATE ROLE billing LOGIN' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = ''billing'')\\\\gexec\n"
    printf "ALTER ROLE billing PASSWORD '%s';\n" "$DB_PASS"
    printf "SELECT 'CREATE DATABASE billing OWNER billing' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = ''billing'')\\\\gexec\n"
} | docker exec -i cloud-db sh -lc 'psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 -q'

docker exec -i cloud-db sh -lc 'psql -U "$POSTGRES_USER" -d billing -tAc "SELECT 1"' >/dev/null
echo "prepare-ok: база и роль billing готовы"
