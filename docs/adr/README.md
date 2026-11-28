# Architecture Decision Records

Короткие записи о значимых решениях: контекст → решение → последствия → отвергнутые альтернативы.
Решение не переписывается задним числом: если оно меняется, добавляется новый ADR со ссылкой на старый.

| № | Решение |
|---|---|
| [0001](0001-async-import-with-celery.md) | Асинхронный импорт через Celery + Redis |
| [0002](0002-streaming-xlsx-reading.md) | Потоковое чтение XLSX через openpyxl `read_only` |
| [0003](0003-idempotent-upsert.md) | Идемпотентный импорт: bulk upsert по естественным ключам |
| [0004](0004-import-error-policy.md) | Переключаемая политика ошибок строк |
| [0005](0005-service-layer.md) | Слои services / selectors и доменные приложения |
| [0006](0006-typed-configuration.md) | Типизированная конфигурация на pydantic-settings |
| [0007](0007-analytics-in-database.md) | Аналитика агрегатами в БД |
