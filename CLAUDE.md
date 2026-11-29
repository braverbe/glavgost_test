# Правила проекта для AI-агентов

Спецификация — `docs/` (начинать с `docs/README.md`). Решения и их обоснования — `docs/adr/`.

## Соглашения

- Код, идентификаторы, сообщения коммитов (Conventional Commits) — на английском.
  Docstrings, комментарии, README и `docs/` — на русском.
- Слои: views/serializers — только транспорт; запись — сервисный слой (`services.py`;
  в `imports` он разбит на `services.py`, `pipeline.py`, `strategies.py`, `writer.py`);
  чтение — `selectors.py` (ADR-0005). Доменные приложения не импортируют `imports` и `analytics`.
- Конфигурация — только через `config/env.py` (`AppSettings`); прикладной код читает
  `django.conf.settings`.
- Деньги — `Decimal`, время — aware datetime в UTC.

## Тесты

- `tests/acceptance/` — замороженный контракт из ветки `spec`. **Не изменять** при реализации;
  если тест кажется неверным — остановиться и согласовать с человеком (docs/testing.md).
- Новый код — с unit-тестами в `tests/unit/`.

## Команды

```bash
uv run ruff check . && uv run ruff format --check . && uv run mypy .
uv run pytest                    # нужен PostgreSQL: docker compose up -d db
```
