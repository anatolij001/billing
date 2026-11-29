#!/usr/bin/env bash
# Деплой контура на Pi: упаковка → передача → распаковка → сборка → запуск → миграции → проверка.
set -euo pipefail
cd "$(dirname "$0")/.."

HOST=${HOST:-rpisan}
DIR=${DIR:-/srv/billing}
TARBALL=${TARBALL:-/tmp/billing-deploy-$$.tgz}
TARGET="http://10.8.0.2:8230/healthz"

echo "→ упаковка"
tar --exclude=.git --exclude=.venv --exclude=__pycache__ --exclude=.env \
    --exclude='*.sqlite' --exclude=.pytest_cache --exclude=.ruff_cache \
    --exclude=tests_e2e/artifacts -czf "$TARBALL" .
trap 'rm -f "$TARBALL"' EXIT
NAME=$(basename "$TARBALL")

echo "→ передача на $HOST"
scp -q "$TARBALL" "$HOST:/tmp/"

echo "→ распаковка в $DIR"
ssh -o BatchMode=yes "$HOST" \
    "sudo tar -xzf /tmp/$NAME -C $DIR && rm -f /tmp/$NAME && sudo chown -R root:root $DIR && sudo chmod 600 $DIR/.env"

echo "→ сборка образа"
ssh -o BatchMode=yes "$HOST" "cd $DIR && sudo docker compose build --quiet"

echo "→ запуск и миграции"
ssh -o BatchMode=yes "$HOST" \
    "cd $DIR && sudo docker compose up -d && sudo docker compose run --rm billing alembic upgrade head"

echo "→ проверка"
ssh -o BatchMode=yes "$HOST" \
    "curl -fsS -o /dev/null -w 'healthz=%{http_code}\\n' $TARGET"
