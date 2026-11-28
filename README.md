# Orders Analytics

Django + DRF сервис: импорт истории заказов интернет-магазина из тяжёлого `.xlsx`,
чтение сохранённых данных и сводная аналитика.

> Статус: каркас проекта. Спецификация — в ветке `spec`, реализация — в `feature/implementation`.
> Полный README появится вместе с реализацией.

## Быстрый старт

```bash
docker compose up --build
```

- API-документация (Swagger): http://localhost:8000/api/docs/
- Healthcheck: http://localhost:8000/health/

Если порты 8000 / 5432 заняты, задайте другие: `WEB_HOST_PORT=8010 POSTGRES_HOST_PORT=5442 docker compose up --build`.

## Разработка

```bash
uv sync                      # зависимости (Python 3.13 uv поставит сам)
uv run pre-commit install    # git-хуки: ruff + mypy
make check                   # ruff + mypy
make test                    # pytest в контейнере
```

Конфигурация — только через переменные окружения, все они описаны и валидируются
в [`config/env.py`](config/env.py); пример — [`.env.example`](.env.example).
