# billing — учёт коммунальных начислений и оплат

Замена двух таблиц `.ods` веб-приложением: показания счётчиков, начисления по услугам,
пени, оплаты, долг по объектам (Армавир, Краснодар, Питер-аренда) и отдельный учёт налогов.
Решение, требования и приёмка MVP — `hub/docs/decisions/0012-billing-app.md`.

**Статус:** MVP собран (29.11.2026): импорт `.ods`, ввод периода, оплаты, налоги, печатная
форма, PWA. Что осталось — `STATE.md`.

## Стек

- Python 3.13, FastAPI, SQLModel, Alembic, Jinja2, локальный JS для мгновенного пересчёта
  (HTMX убран: пересчёт «Расхода» и «Суммы» идёт в браузере, сервер считает при сохранении), PWA
- Postgres 17 — существующий кластер `cloud-db` на Pi, отдельная база `billing` и роль `billing`
- Docker: контейнер в `/srv/billing`, вход `https://billing.sidorov-an.ru` через Caddy на VPS
- Вход: одна учётная запись админа, пароль argon2. Роли `admin`/`owner` есть в модели, отдельные
  учётки и TOTP отложены до после MVP

## Структура

```
app/            FastAPI: config, db, models, money, security, audit, queries, routers, шаблоны, static
migrations/     Alembic (0001_init)
scripts/        парсер .ods, импорт, создание пользователя, иконки PWA
deploy/         юнит и скрипт ежедневного дампа базы в staging restic
tests/          pytest: расчёт, парсер, импорт, веб, контрольный месяц
Dockerfile, compose.yaml, .env.example
```

## Локальный запуск

```bash
uv sync
cp .env.example .env          # заполнить BILLING_SECRET_KEY; локально можно SQLite
uv run alembic upgrade head
uv run python -m scripts.create_user --login admin --name "Админ"
uv run uvicorn app.main:app --reload
```

Импорт данных (по умолчанию сухой прогон, запись — с `--apply`):

```bash
uv run python -m scripts.import_ods \
  --file "$HOME/Nextcloud/Сидоров АН/Коммуналка/Начисления.ods" \
  --print-file "$HOME/Nextcloud/Сидоров АН/Коммуналка/Общий расчет - Распечатать.ods" \
  --since 2026-11
```

`--since` по умолчанию `2026-11`; показания берутся значениями из файла, не ссылками.
Отчёт печатает только счётчики (блоки, строки, расхождения) — без ФИО, Л/С и сумм.

## Тесты

```bash
uv run pytest -q                  # всё, кроме сверки с рабочим файлом
uv run pytest -q -m control       # сверка с реальными .ods (путь в BILLING_ODS_FILE)
uv run ruff check .
shellcheck -S warning deploy/*.sh
```

Контрольный месяц (приёмка 0012): Кутепов АИ, январь 2025 — свет `114 × 6,53 = 744,42`,
вода `10 × 55,32 = 553,20`. Это проверяет `tests/test_control.py` по рабочему файлу.

## Деплой

1. Роль и база в `cloud-db` (пароль — только в `/srv/billing/.env`, `600`):

   ```bash
   sudo docker exec -i cloud-db psql -U "$POSTGRES_USER" -d postgres -v ON_ERROR_STOP=1 <<'SQL'
   CREATE ROLE billing LOGIN PASSWORD 'ЗАМЕНИТЬ';
   CREATE DATABASE billing OWNER billing;
   SQL
   ```

2. `/srv/billing`: репозиторий + `.env` (`600`) с
   `BILLING_DATABASE_URL=postgresql+psycopg://billing:…@cloud-db:5432/billing`,
   `BILLING_SECRET_KEY` (64+ случайных символа), `BILLING_COOKIE_SECURE=1`,
   `BILLING_ENVIRONMENT=prod`.
3. `docker compose up -d --build`, затем `docker compose run --rm billing alembic upgrade head`
   и `docker compose run --rm billing python -m scripts.create_user --login admin`.
4. Порт: контейнер публикует `10.8.0.2:8230` (только WireGuard), guard-drop-in не нужен.
5. Caddy на `ztv-vps`:

   ```caddy
   billing.sidorov-an.ru {
       reverse_proxy 10.8.0.2:8230
   }
   ```
6. Бэкап: `deploy/billing-backup.sh` → `/usr/local/sbin/`, юнит и таймер в `/etc/systemd/system/`,
   `systemctl enable --now billing-backup.timer`. Дамп ложится в `/srv/backup/staging` и попадает
   в существующий снимок restic облака.
7. Проверка: `curl -sS -o /dev/null -w '%{http_code}\n' https://billing.sidorov-an.ru/` → `200`,
   установка PWA на Android, печать месяца, восстановление дампа во временную базу.

## Период и проверки

- На странице периода кнопка «Создать <месяц>» готовит следующий месяц: по строке на каждую
  услугу, `Пред` = `Тек` текущего периода, тариф переносится.
- «Расход» и «Сумма» считаются в браузере при вводе; при сохранении сервер пересчитывает и
  округляет (показания до 3 знаков, тариф до 4, деньги до копейки).
- Кнопка «Заполнить Пред» подставляет показания прошлого месяца в пустые поля.
- На телефоне панель «Сохранить / Печать / Создать / Заполнить» закреплена снизу.
- `/checks/readings` — проверка, что «Пред» периода равен «Тек» предыдущего периода
  по каждой услуге (расхождения = замена счётчика или ошибка ввода).

## Сводка, налоги, оплаты, журнал

- Сводка: переключатель месяца (← →), в карточке «начислено / оплачено / долг», кнопка
  «Создать <месяц>» прямо из карточки.
- Налоги: итоги по году (начислено, оплачено, остаток), правка строки, удаление с подтверждением.
- Оплаты: фильтр по объекту/году/месяцу, итог по выборке, подсказка «осталось оплатить».
- Журнал: фильтры по действию и пользователю, по 50 записей на страницу.

## Проверка интерфейса (e2e)

```bash
./scripts/e2e.sh
```

Поднимает uvicorn на временной SQLite с вымышленными данными, запускает системный Chromium
(`/usr/bin/chromium`) через Playwright и проверяет: вход, мгновенный пересчёт «Расхода»/«Суммы»,
создание следующего периода, «Свой…» банк, закреплённую панель действий и отсутствие горизонтальной прокрутки 390×844, подтверждение удаления, переключение месяца на сводке,
регистрацию service worker и манифест PWA, отсутствие ошибок JS. Скриншоты — в
`tests_e2e/artifacts/` (в git не попадают, только тестовые данные).

Нужны: `uv tool install playwright` и установленный Chromium. В обычный `pytest` не входит.

## Деплой и обслуживание

```bash
./scripts/deploy.sh              # упаковка → передача → сборка → up → миграции → healthz
```

На Pi дополнительно стоят таймеры: `billing-backup.timer` (дамп 03:20) и
`billing-restore-check.timer` (1-го числа 04:10, разворачивает последний дамп в временную базу).

- Статика отдаётся с `Cache-Control: public, max-age=600` и `X-Content-Type-Options: nosniff`.
- Вход: не больше 5 неудачных попыток за 5 минут на пару «адрес + логин», неудачи пишутся в журнал
  (`login_failed`, `login_blocked`).
- Индексы `accruals(object_id, year, month)` и `(service_id, year, month)` — под выборку периода.

## Данные и секреты

- Персональные данные (ФИО, адреса, Л/С, ИНН, суммы) — только в рабочей базе; в тестах и
  примерах — вымышленные.
- Секреты — в `.env` (`600`), в git не попадают.
- Исходные `.ods` остаются архивом в Nextcloud.
