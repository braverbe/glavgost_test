# Модель данных

Файл — «плоская» выгрузка (одна строка = одна позиция заказа). В БД она нормализуется:
справочники не дублируются, а заказ хранит ссылки на них.

```mermaid
erDiagram
    CATEGORY ||--o{ PRODUCT : contains
    PRODUCT ||--o{ ORDER_ITEM : "sold as"
    CUSTOMER ||--o{ ORDER : places
    ORDER ||--|{ ORDER_ITEM : contains
    IMPORT_JOB ||--o{ IMPORT_ROW_ERROR : reports

    CATEGORY { bigint id PK
        varchar name UK }
    PRODUCT { bigint id PK
        varchar sku UK
        varchar name
        bigint category_id FK }
    CUSTOMER { bigint id PK
        varchar external_id UK
        varchar name
        varchar email
        varchar city }
    ORDER { bigint id PK
        varchar number UK
        bigint customer_id FK
        varchar status
        timestamptz ordered_at }
    ORDER_ITEM { bigint id PK
        bigint order_id FK
        bigint product_id FK
        int quantity
        numeric unit_price
        numeric total_price "generated" }
    IMPORT_JOB { uuid id PK
        varchar file
        varchar original_file_name
        varchar status
        varchar error_policy
        int total_rows
        int imported_rows
        int failed_rows
        int skipped_rows
        text error_message
        uuid task_id
        timestamptz queued_at
        smallint attempts
        timestamptz created_at
        timestamptz started_at
        timestamptz finished_at }
    IMPORT_ROW_ERROR { bigint id PK
        uuid job_id FK
        int row_number
        jsonb errors }
```

## Таблицы

### `catalog.Category`
| Поле | Тип | Ограничения |
|---|---|---|
| `name` | varchar(255) | unique, непустое |

Иерархии категорий нет (не требуется задачей). Расширение — `parent` FK на себя без
изменения остальных таблиц.

### `catalog.Product`
| Поле | Тип | Ограничения |
|---|---|---|
| `sku` | varchar(64) | unique — естественный ключ товара |
| `name` | varchar(255) | |
| `category` | FK → Category | `PROTECT`: категорию с товарами удалить нельзя |

Цена у товара **не хранится**: цена — свойство продажи, а не товара (см. `OrderItem.unit_price`).

### `customers.Customer`
| Поле | Тип | Ограничения |
|---|---|---|
| `external_id` | varchar(64) | unique — идентификатор покупателя во внешней системе |
| `name` | varchar(255) | |
| `email` | varchar(254) | может быть пустым, **не** уникален (идентичность — `external_id`) |
| `city` | varchar(255) | может быть пустым |

### `orders.Order`
| Поле | Тип | Ограничения |
|---|---|---|
| `number` | varchar(64) | unique — естественный ключ заказа |
| `customer` | FK → Customer | `PROTECT` |
| `status` | varchar(16) | `new` / `paid` / `shipped` / `delivered` / `cancelled`; `CheckConstraint` |
| `ordered_at` | timestamptz | индекс (фильтр по датам, отчёты по периодам); `CHECK`: с 2000 по 2099 год включительно (UTC) |

### `orders.OrderItem`
| Поле | Тип | Ограничения |
|---|---|---|
| `order` | FK → Order | `CASCADE`, `related_name="items"` |
| `product` | FK → Product | `PROTECT` |
| `quantity` | integer | `CHECK quantity > 0` |
| `unit_price` | numeric(12, 2) | `CHECK unit_price >= 0` — цена **на момент заказа** |
| `total_price` | numeric(14, 2) | `GeneratedField(quantity * unit_price)`, хранится в БД |

`UNIQUE (order_id, product_id)` — товар встречается в заказе один раз; это же ключ upsert'а позиции
и индекс для выборки позиций заказа: `order_id` в нём первый, поэтому отдельного индекса по
внешнему ключу нет (он только замедлял бы вставку).

`total_price` вычисляется самой БД: значение невозможно рассинхронизировать с `quantity`
и `unit_price`, а агрегаты по выручке не пересчитывают произведение в каждом запросе.

### `imports.ImportJob`
Задача импорта одного файла. `id` — UUID: публичный идентификатор, который нельзя перебрать.

| Поле | Описание |
|---|---|
| `file`, `original_file_name` | файл в Storage и имя, под которым его загрузили |
| `status` | `pending` → `processing` → `completed` \| `failed` |
| `error_policy` | политика ошибок, **зафиксированная при создании** задачи |
| `total_rows` / `imported_rows` / `failed_rows` / `skipped_rows` | счётчики (обновляются после каждого чанка) |
| `error_message` | причина `failed` на уровне файла (битый файл, нет колонок, …) |
| `task_id`, `queued_at` | токен текущего сообщения очереди и время постановки (ADR-0008) |
| `attempts` | сколько раз задача начиналась; после 3 прерванных попыток — `failed` (ADR-0001) |
| `created_at` / `started_at` / `finished_at` | время жизни задачи |

### `imports.ImportRowError`
| Поле | Описание |
|---|---|
| `job` | FK → ImportJob, `CASCADE` |
| `row_number` | номер строки в файле, как его видит пользователь в Excel (заголовок — строка 1) |
| `errors` | `{"<поле>": ["сообщение", …]}` — ошибки по полям |

Хранится не более `IMPORT_MAX_STORED_ERRORS` записей на задачу; счётчик `failed_rows` — полный.

## Почему так

- **Естественные ключи** (`sku`, `external_id`, `number`) + суррогатные `id`: внешние системы
  ссылаются на естественные ключи, а FK и URL используют компактные `id`.
- **Инварианты в БД** (`UNIQUE`, `CHECK`, `PROTECT`) — данные остаются целостными, даже если
  запись идёт в обход валидации приложения (bulk-операции, ручные правки, будущие сервисы).
- **Диапазон дат заказа ограничен.** `timestamptz` хранит годы, которых нет в `datetime` Python
  (до н. э. и после 9999): такую строку можно записать, но нельзя прочитать — список заказов
  отвечал бы 500. Узкий диапазон (2000–2099) заодно отсекает мусор вроде `1900-01-01`,
  которым Excel показывает почти пустую ячейку с форматом даты.
- **Деньги — `numeric`/`Decimal`**, никогда не `float`. В API деньги отдаются строками.
- **Время — `timestamptz` в UTC** (`USE_TZ=True`).
