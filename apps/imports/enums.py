"""Перечисления импорта без зависимостей от Django: их импортирует и `config/env.py`."""

from enum import StrEnum


class ImportErrorPolicy(StrEnum):
    """Что делать с невалидными строками файла (ADR-0004)."""

    SKIP_INVALID_ROWS = "skip_invalid_rows"
    ABORT_ON_ERROR = "abort_on_error"
