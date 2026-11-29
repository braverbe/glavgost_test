# HTTP API

Базовый префикс — `/api/v1/`. Интерактивная документация (OpenAPI 3, генерируется из кода):
`/api/docs/`. Все эндпойнты открыты: аутентификации задание не требует; она включается
настройками `DEFAULT_AUTHENTICATION_CLASSES` и `DEFAULT_PERMISSION_CLASSES`.

## Общие соглашения

- JSON, `snake_case`.
- **Деньги** — строки с двумя знаками после точки: `"51000.00"` (без потерь точности `float`).
- **Дата-время** — ISO 8601 в UTC: `"2026-01-10T10:00:00Z"`. **Дата** — `"2026-01-10"`.
- **Фильтры по датам** `date_from` / `date_to` — даты, обе границы **включительно**
  (`date_to=2026-01-15` включает весь день 15 января).
- **Пагинация** списков: `?page=N&page_size=M`; `page_size` по умолчанию `API_PAGE_SIZE` (50),
  значения больше `API_MAX_PAGE_SIZE` (500) обрезаются до максимума.

  ```json
  {"count": 6, "next": "http://…?page=2", "previous": null, "results": [ … ]}
  ```
- **Сортировка** списков: `?ordering=<поле>` / `?ordering=-<поле>`.
- Непагинированные отчёты возвращают объект `{"results": [ … ]}` — так в ответ можно
  добавить метаданные без поломки клиентов.
- Фильтр по несуществующему `id` (например, `category=999999`) — ошибка `400`, а не пустой ответ:
  опечатку клиента видно сразу.
- Необязательные строковые поля без значения отдаются пустой строкой `""`, а не `null`.
- Новые поля в ответах могут добавляться — это обратно совместимое изменение;
  удаление или переименование поля — только в новой версии API.

### Формат ошибок

Единый для всех эндпойнтов:

```json
{
  "type": "validation_error",
  "errors": [
    {"code": "required", "detail": "Обязательное поле.", "attr": "file"}
  ]
}
```

| `type` | HTTP | Когда |
|---|---|---|
| `validation_error` | 400 | невалидное тело запроса или query-параметры; `attr` — имя поля/параметра |
| `client_error` | 404, 405, … | ресурс не найден и т. п.; `attr` — `null` |
| `server_error` | 500 | непредвиденная ошибка; детали только в логах |

Клиент опирается на `type`, `code` и `attr`; текст `detail` — для человека и может меняться.

---

## Импорт

### `POST /imports/` — загрузить файл

`multipart/form-data`, поле `file`. Ответ — `202 Accepted`, заголовок `Location: /api/v1/imports/{id}/`.

```json
{
  "id": "6f1c…",
  "status": "pending",
  "error_policy": "skip_invalid_rows",
  "original_file_name": "orders.xlsx",
  "total_rows": 0,
  "imported_rows": 0,
  "failed_rows": 0,
  "skipped_rows": 0,
  "error_message": "",
  "created_at": "2026-11-28T12:00:00Z",
  "started_at": null,
  "finished_at": null
}
```

Ошибки `400` (`attr: "file"`): `required`, `invalid_extension`, `invalid_file_format`, `file_too_large`
(размер файла или распакованный размер по каталогу ZIP). Превышение `IMPORT_UPLOAD_RATE` — `429`
(`client_error`, код `throttled`). Если брокер очередей недоступен, ответ всё равно `202`: задача
остаётся `pending` и ставится в очередь восстановлением (docs/import.md).

`skipped_rows` — валидные строки заказов, отклонённых из-за невалидной строки (docs/import.md#политики-ошибок-строк).

### `GET /imports/` — список задач

Пагинированный, новые сначала.

### `GET /imports/{id}/` — статус задачи

Тот же объект, что в ответе на `POST`. Клиент опрашивает его до `completed` / `failed`.

### `GET /imports/{id}/errors/` — ошибки строк

Пагинированный, по возрастанию `row_number`.

```json
{"count": 2, "next": null, "previous": null, "results": [
  {"row_number": 3, "errors": {"quantity": ["…"]}},
  {"row_number": 7, "errors": {"unit_price": ["…"], "product_sku": ["…"]}}
]}
```

---

## Данные

### `GET /orders/` — заказы

```json
{
  "id": 1,
  "number": "ORD-1",
  "status": "delivered",
  "ordered_at": "2026-01-10T10:00:00Z",
  "customer": {"id": 1, "external_id": "C-1", "name": "Анна Смирнова"},
  "items_count": 2,
  "total_amount": "51000.00"
}
```

| Параметр | Описание |
|---|---|
| `number` | номер заказа, точное совпадение |
| `status` | точное совпадение |
| `customer` | id покупателя |
| `category` | id категории: заказы, содержащие хотя бы один товар категории (без дублей) |
| `date_from`, `date_to` | по `ordered_at`, включительно; `date_from > date_to` — `400`, как в отчётах |
| `ordering` | `ordered_at`, `total_amount`, `number`; по умолчанию `-ordered_at` |

`items_count` — число позиций (строк) заказа, `total_amount` — сумма `total_price` позиций.
Оба включают все позиции заказа (в том числе для отменённых заказов —
это данные, а не выручка).

### `GET /orders/{id}/` — заказ с позициями

Поля списка плюс:

```json
"items": [
  {
    "id": 1,
    "product": {"id": 1, "sku": "SKU-PHONE", "name": "Смартфон X",
                "category": {"id": 1, "name": "Электроника"}},
    "quantity": 1,
    "unit_price": "50000.00",
    "total_price": "50000.00"
  }
]
```

### `GET /products/`, `GET /products/{id}/` — товары

```json
{"id": 1, "sku": "SKU-PHONE", "name": "Смартфон X", "category": {"id": 1, "name": "Электроника"}}
```

Параметры: `category` (id), `search` (по `sku` и `name`, без учёта регистра),
`ordering` (`sku`, `name`; по умолчанию `sku`).

### `GET /categories/`, `GET /categories/{id}/` — категории

```json
{"id": 1, "name": "Электроника", "products_count": 2}
```

Параметры: `ordering` (`name`, `products_count`; по умолчанию `name`).

### `GET /customers/`, `GET /customers/{id}/` — покупатели

```json
{"id": 1, "external_id": "C-1", "name": "Анна Смирнова", "email": "anna@example.com",
 "city": "Москва", "orders_count": 2}
```

Параметры: `city` (точное совпадение), `search` (по `name`, `email`, `external_id`),
`ordering` (`name`, `orders_count`; по умолчанию `name`).

---

## Аналитика

### Бизнес-правила

1. **Выручка** — сумма `total_price` позиций. **Отменённые заказы (`cancelled`) не учитываются
   ни в одном отчёте.**
2. Общие фильтры всех отчётов: `date_from`, `date_to` (по `ordered_at`, включительно),
   `category` (id). С `category` метрики считаются **только по позициям этой категории**:
   выручка — сумма позиций категории, `orders_count` — заказы, где такие позиции есть.
   «Отчёт по одной категории» = `summary?category=X` + `top-products?category=X`.
3. Денежные средние округляются до копеек по правилу `ROUND_HALF_UP`.
4. Пустая выборка — не ошибка: нули и пустые списки.
5. Невалидные параметры (`date_from > date_to`, неизвестное значение, `limit` вне диапазона) → `400`.

### `GET /analytics/summary/`

```json
{
  "total_revenue": "63050.00",
  "orders_count": 5,
  "items_sold": 14,
  "customers_count": 3,
  "average_order_value": "12610.00"
}
```

`items_sold` — сумма `quantity`; `customers_count` — уникальные покупатели;
`average_order_value` — `total_revenue / orders_count` (`"0.00"` при нуле заказов).

### `GET /analytics/top-products/`

| Параметр | Значения | По умолчанию |
|---|---|---|
| `limit` | 1…100 | 10 |
| `order_by` | `revenue`, `quantity` | `revenue` |

```json
{"results": [
  {"product_id": 1, "sku": "SKU-PHONE", "name": "Смартфон X",
   "category_id": 1, "category_name": "Электроника",
   "quantity_sold": 1, "revenue": "50000.00", "orders_count": 1}
]}
```

Сортировка по выбранной метрике по убыванию, при равенстве — по `sku` по возрастанию.

### `GET /analytics/categories/`

```json
{"results": [
  {"category_id": 1, "category_name": "Электроника",
   "revenue": "52950.00", "quantity_sold": 7, "orders_count": 3}
]}
```

Только категории с продажами в выборке; по убыванию `revenue`, при равенстве — по `category_name`.

### `GET /analytics/revenue-by-period/`

| Параметр | Значения | По умолчанию |
|---|---|---|
| `granularity` | `day`, `week`, `month` | `month` |

```json
{"results": [
  {"period": "2026-01-01", "revenue": "58400.00", "orders_count": 3},
  {"period": "2026-02-01", "revenue": "4650.00", "orders_count": 2}
]}
```

`period` — начало периода (неделя начинается с понедельника), в UTC. Только периоды
с продажами, по возрастанию.

---

## Служебные

| Эндпойнт | Описание |
|---|---|
| `GET /health/` | `200 {"status": "ok"}` или `503 {"status": "unavailable"}`, если недоступна БД |
| `GET /api/schema/` | OpenAPI-схема |
| `GET /api/docs/` | Swagger UI |
