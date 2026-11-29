# billing — учёт коммунальных начислений и оплат

Замена двух таблиц `.ods` веб-приложением: показания счётчиков, начисления по услугам,
пени, оплаты, долг по объектам (Армавир, Краснодар, Питер-аренда) и отдельный учёт налогов.
Решение, требования и приёмка MVP — `hub/docs/decisions/0012-billing-app.md`.

**Статус:** заведён контур (29.11.2026). Каркас приложения ещё не создан — см. `STATE.md`.

## Стек (из решения 0012)

- Python 3.13, FastAPI, SQLAlchemy/SQLModel, Alembic
- Jinja2 + HTMX, PWA-манифест — без сборки фронтенда
- Postgres 17 (отдельная база `billing` в существующем кластере на Pi)
- Docker: контейнер в `/srv/billing`, вход `https://billing.sidorov-an.ru` через Caddy на VPS

## Планируемая структура

```
app/            # FastAPI: routers, models, templates, static
migrations/     # Alembic
scripts/        # парсер .ods, импорт, обслуживание
tests/          # pytest: расчёты, импорт, роли, печатная форма
Dockerfile
compose.yaml
.env.example    # имена переменных без значений
```

## Локальный запуск (после появления каркаса)

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env          # заполнить локальные значения
alembic upgrade head
uvicorn app.main:app --reload
```

## Тесты

```bash
pytest -q
ruff check .
```

Контрольные числа для теста импорта и расчёта: Кутепов АИ, январь 2025 — свет
`114 × 6,53 = 744,42`, вода `10 × 55,32 = 553,20`.

## Деплой (согласуется с хабом)

1. Каталог `/srv/billing` на Pi, `.env` с паролем БД (`600`).
2. Порт приложения публикуется только для WireGuard: guard-скрипт
   `/usr/local/sbin/cloud-8080-guard.sh` с `PORT=<порт> ALLOWED=10.8.0.0/24`
   (drop-in в `/etc/systemd/system/docker.service.d/`).
3. Сайт `billing.sidorov-an.ru` в Caddy на VPS → `reverse_proxy 10.8.0.2:<порт>`.
4. Бэкап: `pg_dump` базы `billing` в restic облака.

Номер порта, домен и параметры базы фиксирует хаб: `hub/machines/rpi5.md`.

## Данные

- Персональные данные (ФИО, адреса, Л/С, ИНН, суммы) — только в рабочей базе, не в git.
- Секреты — в `.env` (`600`), в репозиторий не попадают.
- Исходные таблицы `~/Nextcloud/Сидоров АН/Коммуналка/*.ods` после переноса остаются архивом.
