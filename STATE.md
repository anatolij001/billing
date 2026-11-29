# Состояние: 2026-11-29

## Сейчас

- MVP собран и развёрнут на Pi: контейнер `billing-billing-1` в `/srv/billing`, база `billing`
  в `cloud-db`, миграция `0001_init`, админ `admin`, порт `10.8.0.2:8230` (health 200).
- Импорт с 2026-11 выполнен: 58 начислений (ноябрь и декабрь 2026), 13 записей налогов,
  37 услуг, 5 объектов; печать за ноябрь 2026 — 5 блоков.
- Бэкап: `billing-backup.timer` (03:20) → `/srv/backup/staging`, дамп в последнем снимке restic;
  восстановление проверено скриптом `deploy/restore-check.sh` (58 начислений, 13 налогов).

## Известные проблемы

- `https://billing.sidorov-an.ru` пока не отвечает: DNS уже указывает на VPS, но сайта в Caddy
  нет (TLS `unrecognized name`). Проверка HTTPS и установка PWA на Android — после этого шага.
- Пароль админа лежит в `/srv/billing/.env` (`600`) как `BILLING_ADMIN_PASSWORD`;
  сменить — `docker compose run --rm billing python -m scripts.create_user --login admin`.
- В листе «Питер - аренда» два блока за апрель 2026; импорт берёт более заполненный.
- Отдельные учётки `owner` (Дементова ВИ) и TOTP отложены до после MVP.

## Следующий шаг

- Добавить сайт в Caddy на `ztv-vps`: `billing.sidorov-an.ru { reverse_proxy 10.8.0.2:8230 }`,
  проверить `curl -o /dev/null -w '%{http_code}' https://billing.sidorov-an.ru/` → `200`,
  вход под админом, печать месяца, установка PWA на Android.
- Затем: перенести текущий месяц из таблицы в приложение и оставить `.ods` архивом.

