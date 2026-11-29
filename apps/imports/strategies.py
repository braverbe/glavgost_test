"""Политики обработки невалидных строк (Strategy, ADR-0004)."""

from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, replace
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
    """Для завершённого импорта `total_rows = imported_rows + failed_rows + skipped_rows`."""

    total_rows: int = 0
    imported_rows: int = 0
    failed_rows: int = 0
    #: Валидные строки заказов, отклонённых из-за невалидной строки (`skip_invalid_rows`).
    skipped_rows: int = 0


@dataclass(frozen=True, slots=True)
class ValidationSummary:
    """Итог прохода валидации (ничего не пишет в данные, только журнал ошибок строк)."""

    total_rows: int
    failed_rows: int
    #: Заказы, в которых есть хотя бы одна невалидная строка с определимым номером заказа.
    rejected_orders: frozenset[str]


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

    def _validate(self) -> ValidationSummary:
        """Первый проход: разбор всех строк без записи данных; ошибки строк — в журнал.

        Обе политики сначала валидируют файл целиком: ошибка уровня файла посреди листа
        обнаруживается до записи, а `skip_invalid_rows` узнаёт, какие заказы отклонить.
        Память растёт только с числом отклонённых заказов.
        """
        total_rows = 0
        rejected_orders: set[str] = set()
        with self._open_table() as table:
            parser = OrderRowParser(table.header)
            for chunk in batched(table.rows, self._chunk_size, strict=False):
                for raw in chunk:
                    result = parser.parse(raw)
                    if isinstance(result, RowError):
                        self._errors.add(result)
                        if result.order_number is not None:
                            rejected_orders.add(result.order_number)
                self._errors.flush()
                total_rows += len(chunk)
        return ValidationSummary(
            total_rows=total_rows,
            failed_rows=self._errors.count,
            rejected_orders=frozenset(rejected_orders),
        )

    def _valid_rows(self, parser: OrderRowParser, chunk: Iterable[RawRow]) -> list[OrderRow]:
        """Второй проход: валидные строки чанка (ошибки уже учтены первым проходом)."""
        return [row for row in map(parser.parse, chunk) if isinstance(row, OrderRow)]

    def _save_progress(self, counters: ImportCounters) -> None:
        ImportJob.objects.filter(pk=self._job.pk).update(**asdict(counters))


class SkipInvalidRowsStrategy(ImportStrategy):
    """Невалидная строка отклоняет **весь свой заказ** (ADR-0004): частично сохранённый
    заказ молча искажал бы выручку. Первый проход находит такие заказы, второй пишет
    остальное чанками; каждый чанк — транзакция вместе с прогрессом, поэтому клиент
    видит согласованный прогресс по ходу записи."""

    def run(self) -> ImportOutcome:
        summary = self._validate()
        self.counters = ImportCounters(
            total_rows=summary.total_rows, failed_rows=summary.failed_rows
        )
        self._save_progress(self.counters)

        with self._open_table() as table:
            parser = OrderRowParser(table.header)
            for chunk in batched(table.rows, self._chunk_size, strict=False):
                valid = self._valid_rows(parser, chunk)
                accepted = [r for r in valid if r.order_number not in summary.rejected_orders]
                counters = replace(
                    self.counters,
                    imported_rows=self.counters.imported_rows + len(accepted),
                    skipped_rows=self.counters.skipped_rows + len(valid) - len(accepted),
                )
                with transaction.atomic():
                    lock_import_writes(exclusive=False)
                    write_order_rows(accepted)
                    self._save_progress(counters)
                self.counters = counters
        return ImportOutcome(self.counters)


class AbortOnErrorStrategy(ImportStrategy):
    """«Всё или ничего». Первый проход только валидирует (и сообщает обо **всех** невалидных
    строках), второй пишет данные в одной транзакции. Файл читается дважды, зато в памяти
    не держится ничего, кроме чанка."""

    def run(self) -> ImportOutcome:
        summary = self._validate()
        if summary.failed_rows:
            self.counters = ImportCounters(
                total_rows=summary.total_rows, failed_rows=summary.failed_rows
            )
            return ImportOutcome(
                self.counters,
                error_message=(
                    f"Невалидных строк: {summary.failed_rows}. По политике "
                    f"{ImportErrorPolicy.ABORT_ON_ERROR} данные не сохранены."
                ),
            )
        self.counters = ImportCounters(total_rows=summary.total_rows)
        self._save_progress(self.counters)
        self._write_all()
        self.counters = replace(self.counters, imported_rows=summary.total_rows)
        return ImportOutcome(self.counters)

    def _write_all(self) -> None:
        with transaction.atomic(), self._open_table() as table:
            # Одна транзакция на все чанки: глобальный порядок блокировок строк нарушается
            # между чанками, поэтому на время записи исключаем другие импорты (locks.py).
            lock_import_writes(exclusive=True)
            parser = OrderRowParser(table.header)
            for chunk in batched(table.rows, self._chunk_size, strict=False):
                valid = self._valid_rows(parser, chunk)
                if len(valid) != len(chunk):  # файл в Storage не должен меняться между проходами
                    raise ImportFileError("Файл изменился во время импорта.")
                write_order_rows(valid)


STRATEGIES: Final[Mapping[ImportErrorPolicy, type[ImportStrategy]]] = {
    ImportErrorPolicy.SKIP_INVALID_ROWS: SkipInvalidRowsStrategy,
    ImportErrorPolicy.ABORT_ON_ERROR: AbortOnErrorStrategy,
}
