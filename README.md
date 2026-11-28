# Orders Analytics

Django + DRF сервис: импорт истории заказов интернет-магазина из тяжёлого `.xlsx`,
чтение сохранённых данных и сводная аналитика (выручка, топ товаров, отчёты по категориям
и периодам).

- **Импорт** — асинхронный (Celery), потоковый (память не растёт с размером файла),
  идемпотентный (повторная загрузка не создаёт дублей), с переключаемой политикой ошибок строк.
- **Чтение** — заказы с позициями, товары, категории, покупатели: фильтры, поиск, сортировка,
  пагинация, без N+1.
- **Аналитика** — агрегаты считаются в PostgreSQL одним запросом на отчёт.

Спецификация, архитектура и обоснование решений — в [`docs/`](docs/README.md)
(в том числе [ADR](docs/adr/README.md)).

## Быстрый старт

Нужен только Docker; запросы ниже — через `curl` или Swagger UI. `make` необязателен:
рядом с каждой целью указана обычная команда.

```bash
docker compose up --build
```

Поднимутся PostgreSQL, Redis, одноразовый сервис миграций, `web` (dev-сервер с автоперезагрузкой),
`worker` (Celery) и `beat` (периодическое восстановление зависших импортов).

| Что | Где |
|---|---|
| Swagger UI | http://localhost:8000/api/docs/ |
| OpenAPI-схема | http://localhost:8000/api/schema/ |
| Healthcheck | http://localhost:8000/health/ |
| Админка | http://localhost:8000/admin/ (`docker compose run --rm web python manage.py createsuperuser`) |

Порты заняты? `WEB_HOST_PORT=8010 POSTGRES_HOST_PORT=5442 docker compose up --build`.

### Проверить работу за пару минут

В репозитории есть готовый образец [`examples/orders_sample.xlsx`](examples/orders_sample.xlsx):
200 строк, из них 7 намеренно битых (сохранится 172: ещё 21 строка — из тех же заказов). Его можно загрузить и без терминала — через
[Swagger UI](http://localhost:8000/api/docs/) (`POST /api/v1/imports/` → Try it out).

```bash
# 1. Загрузить образец — ответ 202 и ссылка на задачу в заголовке Location
curl -i -F "file=@examples/orders_sample.xlsx" http://localhost:8000/api/v1/imports/

# 2. Следить за прогрессом (в skip_invalid_rows — по чанкам, в abort_on_error — в конце)
curl http://localhost:8000/api/v1/imports/<id>/
curl http://localhost:8000/api/v1/imports/<id>/errors/      # невалидные строки и причины

# 3. Смотреть данные и отчёты
curl "http://localhost:8000/api/v1/orders/?status=delivered&date_from=2026-01-01&ordering=-total_amount"
curl "http://localhost:8000/api/v1/analytics/summary/?date_from=2026-01-01&date_to=2026-03-31"
curl "http://localhost:8000/api/v1/analytics/top-products/?limit=5&order_by=quantity"
curl "http://localhost:8000/api/v1/analytics/categories/"
curl "http://localhost:8000/api/v1/analytics/revenue-by-period/?granularity=month"
```

В Windows PowerShell вместо `curl` пишите `curl.exe`.

### Тяжёлый файл

```bash
# 500 000 строк, 0.1 % намеренно битых, ~30 с            (make sample-data [ROWS=20000])
docker compose run --rm web python manage.py generate_orders_file data/orders.xlsx --rows 500000 --invalid-ratio 0.001

curl -i -F "file=@data/orders.xlsx" http://localhost:8000/api/v1/imports/

# то же без HTTP и Celery: тот же сервис, та же задача в БД        (make import-sample)
docker compose run --rm web python manage.py import_orders data/orders.xlsx
```

## API

| Метод и путь | Назначение |
|---|---|
| `POST /api/v1/imports/` | загрузить `.xlsx` (multipart, поле `file`) → `202` + `Location` |
| `GET /api/v1/imports/`, `/{id}/` | задачи импорта: статус, политика, счётчики |
| `GET /api/v1/imports/{id}/errors/` | ошибки строк: номер строки в Excel и ошибки по полям |
| `GET /api/v1/orders/`, `/{id}/` | заказы; фильтры `number`, `status`, `customer`, `category`, `date_from`, `date_to` |
| `GET /api/v1/products/`, `/categories/`, `/customers/` | справочники с поиском и счётчиками |
| `GET /api/v1/analytics/summary/` | выручка, число заказов и единиц, покупатели, средний чек |
| `GET /api/v1/analytics/top-products/` | топ-N по выручке или количеству |
| `GET /api/v1/analytics/categories/` | отчёт по категориям |
| `GET /api/v1/analytics/revenue-by-period/` | выручка по дням / неделям / месяцам |

Все отчёты принимают `date_from`, `date_to` (включительно) и `category`; отменённые заказы
в выручку не входят. Ошибки — в едином формате `{"type", "errors": [{"code", "detail", "attr"}]}`.
Полный контракт — [docs/api.md](docs/api.md), формат файла — [docs/import.md](docs/import.md).

## Конфигурация

Только переменные окружения; все они типизированы и валидируются при старте в
[`config/env.py`](config/env.py) (pydantic-settings): опечатка в значении роняет процесс сразу
с понятной ошибкой. Пример — [`.env.example`](.env.example).

### Политика ошибок строк

| `IMPORT_ERROR_POLICY` | Поведение |
|---|---|
| `skip_invalid_rows` (по умолчанию) | битые строки пропускаются и попадают в отчёт, остальное сохраняется |
| `abort_on_error` | «всё или ничего»: при любой битой строке не сохраняется ничего, в отчёте — все битые строки |

```bash
IMPORT_ERROR_POLICY=abort_on_error docker compose up
```

Политика фиксируется в задаче при её создании и видна в API (`error_policy`).

### Production

Образ `production` (`docker build --target production .`): gunicorn (число воркеров —
`WEB_CONCURRENCY`, по умолчанию 4), статика через WhiteNoise, Docker `HEALTHCHECK`,
процесс не от root. Celery worker и beat — тот же образ с командами
`celery -A config worker` и `celery -A config beat` (beat — ровно один экземпляр).

Обязательны `SECRET_KEY`, `DATABASE_URL`, `CELERY_BROKER_URL`, `ALLOWED_HOSTS`. При
`DEBUG=false` слабый `SECRET_KEY` (короче 50 символов) не даёт процессу запуститься.
За reverse proxy с TLS:

| Переменная | Значение | Зачем |
|---|---|---|
| `USE_X_FORWARDED_PROTO` | `true` | прокси терминирует TLS и передаёт `X-Forwarded-Proto` |
| `SECURE_SSL_REDIRECT` | `true` | HTTP → HTTPS (кроме `/health/` для healthcheck) |
| `SECURE_HSTS_SECONDS` | `31536000` | браузер ходит только по HTTPS |
| `SECURE_HSTS_INCLUDE_SUBDOMAINS`, `SECURE_HSTS_PRELOAD` | `true` | HSTS для поддоменов и preload-списков |
| `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` | `true` | cookie только по HTTPS |
| `CSRF_TRUSTED_ORIGINS` | `https://orders.example.com` | origin'ы для форм (админка) |
| `API_NUM_PROXIES` | `1` | IP клиента для лимита загрузок — из `X-Forwarded-For` за одним прокси |
| `CACHE_URL` | `redis://…/1` | общий для процессов счётчик лимита загрузок |

CI проверяет такую конфигурацию командой `manage.py check --deploy --fail-level WARNING`.

## Производительность

Замеры на ноутбуке (Apple Silicon, Docker Desktop), файл из `make sample-data`:
500 000 строк, 38 МБ, ~167 тыс. заказов, 25 тыс. покупателей, 5 тыс. товаров, 0.1 % битых строк.

| Операция | Результат |
|---|---|
| Генерация файла | 29 с |
| Импорт через API + Celery | 99 с (~5 000 строк/с): два прохода — валидация и запись; 487 битых строк описаны в отчёте, 1 276 строк их заказов пропущены (заказ целиком) |
| Пиковая память процесса импорта (`DEBUG=false`) | 109 МБ на 100 тыс. строк, 144 МБ на 500 тыс. |

Память не накапливается по ходу импорта: строки читаются потоково, пишутся чанками.
Разница между 100 и 500 тыс. строк — разбор всего листа при открытии: в сгенерированных
файлах нет тега `<dimension>`, и openpyxl ищет размеры листа целиком (подробно — [ADR-0002](docs/adr/0002-streaming-xlsx-reading.md)).

Время ответа API на этих данных (~600 тыс. позиций; dev-сервер с `DEBUG=true`, лучшее из трёх):

| Запрос | Время |
|---|---|
| `GET /orders/` (сортировка по дате, страница 50) | 0.02 с |
| `GET /orders/?category=…` | 0.04 с |
| `GET /orders/?ordering=-total_amount` | 0.35 с — сумма нужна по всем заказам |
| `GET /orders/{id}/` | 0.01 с |
| `GET /analytics/summary/` | 0.14 с |
| `GET /analytics/revenue-by-period/` | 0.35 с |
| `GET /analytics/top-products/` | 0.40 с |
| `GET /analytics/categories/` | 0.58 с |

Итоги заказа в списке считаются коррелированными подзапросами, а не `JOIN … GROUP BY`:
PostgreSQL вычисляет их только для строк страницы, поэтому список по дате не зависит
от размера базы (с `GROUP BY` было 0.32 с).

## Архитектура в двух словах

```
HTTP (views/serializers) ─┐
Celery task              ─┼─► services (запись) / selectors (чтение) ─► models ─► PostgreSQL
manage.py import_orders  ─┘
```

- Импорт: **Reader** (потоковое чтение XLSX, реестр форматов) → **Schema** (pydantic: алиасы
  заголовков, разбор значений, ошибки по полям) → **Strategy** политики ошибок → **Writer**
  (bulk upsert через сервисы доменных приложений, фиксированное число запросов на чанк).
- Доменные приложения `catalog`, `customers`, `orders` не зависят от `imports` и `analytics`:
  новый источник данных или отчёт добавляется без изменения ядра.
- Инварианты — в БД: `UNIQUE` по естественным ключам, `CHECK`, `PROTECT`, сумма позиции —
  `GeneratedField`.

Подробно — [docs/architecture.md](docs/architecture.md), решения и альтернативы — [docs/adr/](docs/adr/README.md).

## Разработка

```bash
uv sync                          # окружение (Python 3.13 uv поставит сам)
cp .env.example .env             # для запуска без Docker
uv run pre-commit install        # хуки: ruff, mypy и базовые проверки
docker compose up -d db          # тестам нужен PostgreSQL

uv run ruff check . && uv run ruff format --check . && uv run mypy .     # make check
uv run pytest                                                            # все тесты
docker compose run --rm web pytest                                       # make test: в контейнере
```

### Тесты

| Набор | Что проверяет |
|---|---|
| `tests/acceptance/` | контракт API «чёрным ящиком»: данные загружаются через импорт, ожидаемые числа посчитаны вручную. Написаны и одобрены **до** реализации (ветка `spec`) и не менялись после |
| `tests/unit/` | разбор значений и заголовков, ридер, политики и сбои импорта, upsert-сервисы, ограничения БД, округление, команды |

CI (GitHub Actions): ruff, mypy, миграции в синхроне с моделями, валидность OpenAPI-схемы,
тесты на PostgreSQL, сборка production-образа.

## Структура

```
config/         настройки (из AppSettings), urls, celery
apps/common/    healthcheck, upsert, пагинация, фильтры
apps/catalog/   Category, Product
apps/customers/ Customer
apps/orders/    Order, OrderItem
apps/imports/   ImportJob, ридеры, схема строки, политики, задача, команды
apps/analytics/ отчёты (selectors + API)
docs/           спецификация и ADR
examples/       образец файла заказов
tests/          acceptance + unit
```

## Ограничения и что дальше

- Аутентификации нет: задание её не требует. Включается в `REST_FRAMEWORK` парой настроек
  `DEFAULT_AUTHENTICATION_CLASSES` и `DEFAULT_PERMISSION_CLASSES`.
- Файл — история заказов с узнаваемыми заголовками, а не любая таблица (см. ADR-0009).
- Категории и артикулы различаются по регистру: «Книги» и «книги» — две категории. Слияние
  требует уникального индекса по `Lower(name)`, а `bulk_create` не умеет `ON CONFLICT` по выражению.
- Повтор товара в заказе заменяет позицию, а не суммируется: иначе повторная загрузка того же
  файла удваивала бы количество (см. ADR-0003).
- Импорт добавляет и обновляет, но не удаляет данные, отсутствующие в новом файле (см. ADR-0003).
- Загруженные файлы хранятся без срока; в production — S3 (`django-storages`) и политика хранения.
- Сортировка заказов по сумме требует итогов по всем заказам; при росте — денормализованная
  сумма заказа с индексом, которую обновляет импорт.
- Для объёмов в десятки миллионов строк: `COPY` + `MERGE` вместо `INSERT … ON CONFLICT`,
  кэш и предагрегированные таблицы для отчётов, cursor-пагинация (см. ADR-0003, ADR-0007).
