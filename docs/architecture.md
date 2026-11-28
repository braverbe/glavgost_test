# Архитектура

## Компоненты

```mermaid
flowchart LR
    client([Клиент / Swagger UI]) -->|HTTP| web[web<br/>Django + DRF]
    web -->|SQL| db[(PostgreSQL)]
    web -->|файл| media[(media volume)]
    web -->|задача, счётчик загрузок| redis[(Redis<br/>брокер и кэш)]
    beat[beat<br/>Celery] -->|восстановление раз в 5 мин| redis
    redis --> worker[worker<br/>Celery]
    worker -->|потоковое чтение| media
    worker -->|bulk upsert| db
    cli([manage.py import_orders]) -->|тот же сервис| db
```

| Компонент | Ответственность |
|---|---|
| `web` | HTTP API: принимает файл, отдаёт данные и аналитику. Тяжёлой работы не делает |
| `worker` | Выполняет импорт: читает файл потоково, валидирует, пишет в БД чанками |
| `beat` | Раз в 5 минут запускает восстановление зависших импортов (ADR-0008). Ровно один экземпляр |
| PostgreSQL | Хранилище. Upsert (`ON CONFLICT`), ограничения целостности, агрегации |
| Redis | Брокер задач и общий для процессов `web` счётчик лимита загрузок. Статус импорта хранится в БД, result backend не нужен |
| media volume | Загруженные файлы, общий для `web` и `worker`. Доступ через Storage API Django |

## Слои

```
HTTP (views, serializers, filters)  ─┐
Celery tasks                         ├─►  services (запись)  ─►  models (ORM)  ─►  PostgreSQL
Management commands                 ─┘    selectors (чтение) ─►
```

- **views / serializers** — только транспорт: разобрать и провалидировать вход, вызвать
  сервис или селектор, сериализовать ответ. Бизнес-логики нет.
- **services** — сценарии записи (use cases): `create_import_job`, `run_import_job`,
  `upsert_products`, … Принимают и возвращают простые типы / dataclass'ы, не знают про HTTP.
  В доменных приложениях сервисный слой — один модуль `services.py`. В `imports` он крупнее
  и разбит на модули по ответственности (`services.py`, `pipeline.py`, `strategies.py`,
  `writer.py` — см. ниже); правило то же: запись в БД — только в сервисном слое.
- **selectors** — сценарии чтения: построение querysets и агрегатов. Переиспользуются
  view'шками и могут переиспользоваться отчётами / экспортом.
- **models** — схема данных и инварианты уровня БД (constraints). Без бизнес-сценариев.

Одна бизнес-операция — одна функция сервиса, которую одинаково вызывают API, Celery и CLI.
Подробнее и альтернативы — [ADR-0005](adr/0005-service-layer.md).

## Структура модулей

```
config/            settings (из typed AppSettings), urls, celery, wsgi/asgi
apps/
  common/          healthcheck, пагинация, общие утилиты API
  catalog/         Category, Product            — справочник товаров
  customers/       Customer                     — покупатели
  orders/          Order, OrderItem             — заказы и позиции
  imports/         ImportJob, ImportRowError    — импорт файлов
    readers/       чтение табличных файлов (XLSX), реестр по формату
    schemas.py     описание колонок и валидация строки → OrderRow
    validators.py  быстрые проверки загружаемого файла (расширение, размер, сигнатура)
    services.py    ┐ сервисный слой импорта: создание задачи и постановка в очередь
    pipeline.py    │ выполнение задачи: захват, выбор политики, фиксация результата
    strategies.py  │ политики ошибок строк: чтение чанками, транзакции, журнал ошибок
    writer.py      ┘ запись чанка через upsert-сервисы доменных приложений
    tasks.py       Celery-задача (тонкая обёртка над pipeline)
    sample_data.py генератор демонстрационного файла
  analytics/       отчёты: только selectors и API, своих моделей нет
tests/
  acceptance/      black-box тесты контракта API (фиксируются до реализации)
  unit/            тесты отдельных модулей (пишутся вместе с кодом)
```

Типовая раскладка доменного приложения:

```
apps/<domain>/
  models.py  admin.py  selectors.py  services.py
  api/serializers.py  api/views.py  api/filters.py  api/urls.py
```

### Правило зависимостей

```mermaid
flowchart BT
    catalog --> orders
    customers --> orders
    orders --> imports
    catalog --> imports
    customers --> imports
    orders --> analytics
    catalog --> analytics
```

Стрелка «A → B» значит «B импортирует A». Доменные приложения (`catalog`, `customers`,
`orders`) ничего не знают об `imports` и `analytics`. Поэтому новый источник данных
(CSV, API партнёра) или новый отчёт добавляется без изменения ядра.

## Поток данных импорта

```mermaid
sequenceDiagram
    autonumber
    participant C as Клиент
    participant W as web
    participant S as Storage
    participant DB as PostgreSQL
    participant Q as Redis
    participant K as worker

    C->>W: POST /api/v1/imports/ (multipart file)
    W->>W: проверка расширения, сигнатуры, размера
    W->>S: сохранить файл
    W->>DB: ImportJob(status=pending, error_policy из настроек)
    W->>Q: run_import_job(job_id) после commit
    W-->>C: 202 Accepted + Location: /api/v1/imports/{id}/
    Q->>K: задача
    K->>DB: status=processing
    loop первый проход: только валидация
        K->>S: потоковое чтение строк
        K->>K: валидация строк → OrderRow / ошибки
        K->>DB: ошибки строк
    end
    loop второй проход: запись по чанкам
        K->>S: потоковое чтение строк
        K->>DB: upsert категорий → товаров → покупателей → заказов → позиций
        K->>DB: счётчики прогресса
    end
    K->>DB: status=completed | failed
    C->>W: GET /api/v1/imports/{id}/
    W-->>C: статус, счётчики, ошибки
```

Внутри импорта три независимых шага с узкими интерфейсами:

1. **Reader** (`readers/`) — отдаёт заголовок и итератор «сырых» строк `RawRow(номер строки, значения)`.
   Ничего не знает о заказах. XLSX-ридер — один из реестра; CSV добавляется новым классом.
2. **Schema** (`schemas.py`) — сопоставляет заголовки с полями по алиасам и превращает сырую
   строку в типизированный `OrderRow` или список ошибок по полям. Ничего не знает о БД.
3. **Writer** (`writer.py`) — получает чанк валидных `OrderRow` и пишет его bulk-upsert'ами
   через сервисы доменных приложений.

## Масштабирование (куда расти)

| Узкое место | Следующий шаг |
|---|---|
| Много одновременных импортов | горизонтально добавить `worker`, отдельная очередь для импорта |
| Файлы не помещаются на общий диск | `django-storages` + S3, воркер читает через временный файл |
| Тяжёлые отчёты на больших объёмах | индексы → кэш ответов → предагрегированные таблицы / materialized views → OLAP (ClickHouse) |
| Чтение мешает записи | read-реплика PostgreSQL для селекторов аналитики |
| `COUNT(*)` в пагинации на миллионах строк | cursor-пагинация для «бесконечных» списков |
