"""Политики обработки невалидных строк (Strategy, ADR-0004)."""

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass
from itertools import batched
from typing import Final
from uuid import UUID

from django.db import transaction

from apps.imports.enums import ImportErrorPolicy
from apps.imports.exceptions import ImportFileError
from apps.imports.locks import lock_import_writes
from apps.imports.models import ImportJob, ImportRowError
from apps.imports.readers import RawRow, Table
from apps.imports.schemas import OrderRow, OrderRowParser, RowError
from apps.imports.writer import write_order_rows

OpenTable = Callable[[], AbstractContextManager[Table]]


@dataclass(frozen=True, slots=True)
class ImportCounters:
    total_rows: int = 0
    imported_rows: int = 0
    failed_rows: int = 0

    def add(self, *, total: int, imported: int) -> "ImportCounters":
        return ImportCounters(
            total_rows=self.total_rows + total,
            imported_rows=self.imported_rows + imported,
            failed_rows=self.failed_rows + total - imported,
        )


@dataclass(frozen=True, slots=True)
class ImportOutcome:
    counters: ImportCounters
    #: Непустое сообщение — импорт завершился ошибкой.
    error_message: str = ""

    @property
    def succeeded(self) -> bool:
        return not self.error_message


class RowErrorLog:
    """Копит ошибки строк и пишет их пачками. Хранит не больше `limit`, но считает все."""

    def __init__(self, *, job_id: UUID, limit: int) -> None:
        self._job_id = job_id
        self._limit = limit
        self._pending: list[ImportRowError] = []
        self._stored = 0
        self.count = 0

    def add(self, error: RowError) -> None:
        self.count += 1
        if self._stored + len(self._pending) < self._limit:
            self._pending.append(
                ImportRowError(
                    job_id=self._job_id, row_number=error.row_number, errors=error.errors
                )
            )

    def flush(self) -> None:
        if self._pending:
            ImportRowError.objects.bulk_create(self._pending)
            self._stored += len(self._pending)
            self._pending.clear()


class ImportStrategy(ABC):
    """Общий каркас: чтение таблицы чанками, разбор строк, учёт ошибок и прогресса."""

    def __init__(
        self,
        *,
        job: ImportJob,
        open_table: OpenTable,
        chunk_size: int,
        max_stored_errors: int,
    ) -> None:
        self._job = job
        self._open_table = open_table
        self._chunk_size = chunk_size
        self._errors = RowErrorLog(job_id=job.pk, limit=max_stored_errors)
        #: Текущее состояние счётчиков; доступно и после исключения (частичный прогресс).
        self.counters = ImportCounters()

    @abstractmethod
    def run(self) -> ImportOutcome: ...

    def _parse(self, parser: OrderRowParser, rows: Iterable[RawRow]) -> list[OrderRow]:
        """Валидные строки — в результат, невалидные — в журнал ошибок."""
        valid: list[OrderRow] = []
        for raw in rows:
            result = parser.parse(raw)
            if isinstance(result, RowError):
                self._errors.add(result)
            else:
                valid.append(result)
        return valid

    def _save_progress(self, counters: ImportCounters) -> None:
        ImportJob.objects.filter(pk=self._job.pk).update(**asdict(counters))


class SkipInvalidRowsStrategy(ImportStrategy):
    """Один проход. Каждый чанк — отдельная транзакция: данные, ошибки строк и прогресс
    фиксируются вместе, поэтому клиент видит согласованный прогресс по ходу импорта."""

    def run(self) -> ImportOutcome:
        with self._open_table() as table:
            parser = OrderRowParser(table.header)
            for chunk in batched(table.rows, self._chunk_size, strict=False):
                valid = self._parse(parser, chunk)
                counters = self.counters.add(total=len(chunk), imported=len(valid))
                with transaction.atomic():
                    lock_import_writes(exclusive=False)
                    write_order_rows(valid)
                    self._errors.flush()
                    self._save_progress(counters)
                self.counters = counters
        return ImportOutcome(self.counters)


class AbortOnErrorStrategy(ImportStrategy):
    """«Всё или ничего». Первый проход только валидирует (и сообщает обо **всех** невалидных
    строках), второй пишет данные в одной транзакции. Файл читается дважды, зато в памяти
    не держится ничего, кроме чанка."""

    def run(self) -> ImportOutcome:
        total_rows = self._validate()
        if self._errors.count:
            self.counters = ImportCounters(total_rows=total_rows, failed_rows=self._errors.count)
            return ImportOutcome(
                self.counters,
                error_message=(
                    f"Невалидных строк: {self._errors.count}. По политике "
                    f"{ImportErrorPolicy.ABORT_ON_ERROR} данные не сохранены."
                ),
            )
        self.counters = ImportCounters(total_rows=total_rows)
        self._save_progress(self.counters)
        self._write_all()
        self.counters = ImportCounters(total_rows=total_rows, imported_rows=total_rows)
        return ImportOutcome(self.counters)

    def _validate(self) -> int:
        total_rows = 0
        with self._open_table() as table:
            parser = OrderRowParser(table.header)
            for chunk in batched(table.rows, self._chunk_size, strict=False):
                self._parse(parser, chunk)
                self._errors.flush()
                total_rows += len(chunk)
        return total_rows

    def _write_all(self) -> None:
        with transaction.atomic(), self._open_table() as table:
            # Одна транзакция на все чанки: глобальный порядок блокировок строк нарушается
            # между чанками, поэтому на время записи исключаем другие импорты (locks.py).
            lock_import_writes(exclusive=True)
            parser = OrderRowParser(table.header)
            for chunk in batched(table.rows, self._chunk_size, strict=False):
                valid = self._parse(parser, chunk)
                if len(valid) != len(chunk):  # файл в Storage не должен меняться между проходами
                    raise ImportFileError("Файл изменился во время импорта.")
                write_order_rows(valid)


STRATEGIES: Final[Mapping[ImportErrorPolicy, type[ImportStrategy]]] = {
    ImportErrorPolicy.SKIP_INVALID_ROWS: SkipInvalidRowsStrategy,
    ImportErrorPolicy.ABORT_ON_ERROR: AbortOnErrorStrategy,
}
