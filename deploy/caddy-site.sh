#!/usr/bin/env bash
# Добавляет сайт billing.sidorov-an.ru в Caddy на VPS: идемпотентно, с бэкапом
# и откатом, если конфиг не проходит validate.
set -euo pipefail

CONF=${CONF:-/etc/caddy/Caddyfile}
DOMAIN=${DOMAIN:-billing.sidorov-an.ru}
UPSTREAM=${UPSTREAM:-10.8.0.2:8230}
BACKUP="$CONF.bak-$(date +%Y%m%d-%H%M%S)"

if grep -q "^${DOMAIN} {" "$CONF"; then
    echo "сайт уже есть: $DOMAIN"
    exit 0
fi

cp -a "$CONF" "$BACKUP"
trap 'if [ $? -ne 0 ]; then cp -a "$BACKUP" "$CONF"; echo "откат из $BACKUP" >&2; fi' EXIT

cat >> "$CONF" <<BLOCK

${DOMAIN} {
        encode zstd gzip
        header Strict-Transport-Security "max-age=31536000"
        reverse_proxy ${UPSTREAM}
}
BLOCK

caddy validate --config "$CONF"
systemctl reload caddy
trap - EXIT
echo "сайт добавлен: $DOMAIN → $UPSTREAM (бэкап $BACKUP)"
