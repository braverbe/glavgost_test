"""Ридер XLSX и выполнение задачи импорта: политики, повторная доставка, сбои."""

import contextlib
import io
import re
import threading
import time
import zipfile
from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from pytest_django.fixtures import Settings
from rest_framework.test import APIClient

from apps.imports import pipeline, strategies, writer
from apps.imports.exceptions import UnreadableFileError
from apps.imports.models import ImportJob, ImportJobStatus, ImportRowError
from apps.imports.readers import get_reader
from apps.imports.services import create_import_job
from apps.orders.models import Order, OrderItem
from tests.acceptance import dataset
from tests.acceptance.client import build_xlsx, build_zip_that_is_not_xlsx
from tests.acceptance.dataset import ANNA, BORIS, CABLE, PHONE, SHIRT, row

pytestmark = pytest.mark.django_db

BLANK = (None,) * len(dataset.HEADERS)


def invalid_row(number: int) -> tuple[object, ...]:
    return row(f"ORD-BAD-{number}", datetime(2026, 1, 1), "new", ANNA, PHONE, 0, 100)


def make_job(content: bytes) -> ImportJob:
    return create_import_job(file=ContentFile(content), file_name="orders.xlsx")


def run(content: bytes) -> ImportJob:
    job = make_job(content)
    pipeline.run_import_job(job.pk)
    job.refresh_from_db()
    return job


# ================================================================================ reader


class TestXlsxReader:
    def read(self, content: bytes) -> tuple[tuple[object, ...], list[tuple[int, Any]]]:
        with get_reader("x.xlsx").open(io.BytesIO(content)) as table:
            return table.header, [(r.number, r.values[0]) for r in table.rows]

    def test_skips_blank_rows_and_keeps_excel_row_numbers(self) -> None:
        header, rows = self.read(build_xlsx([*dataset.ORD_1, BLANK, BLANK, *dataset.ORD_6]))

        assert header == dataset.HEADERS
        assert rows == [(2, "ORD-1"), (3, "ORD-1"), (6, "ORD-6")]

    def test_rejects_zip_that_is_not_a_workbook(self) -> None:
        with pytest.raises(UnreadableFileError):
            self.read(build_zip_that_is_not_xlsx())

    def test_rejects_arbitrary_bytes(self) -> None:
        with pytest.raises(UnreadableFileError):
            self.read(b"definitely not xlsx")

    def test_does_not_swallow_errors_of_the_caller(self) -> None:
        with (
            pytest.raises(LookupError, match="caller"),
            get_reader("x.xlsx").open(io.BytesIO(build_xlsx(dataset.ORD_1))),
        ):
            raise LookupError("caller")


# ============================================================================== pipeline


class TestRowErrorStorage:
    def test_stores_limited_number_of_errors_but_counts_all(self, settings: Settings) -> None:
        settings.IMPORT_MAX_STORED_ERRORS = 2

        job = run(build_xlsx([invalid_row(n) for n in range(5)]))

        assert job.status == ImportJobStatus.COMPLETED
        assert job.failed_rows == 5
        assert ImportRowError.objects.filter(job=job).count() == 2


class TestRedelivery:
    def test_finished_job_is_not_processed_again(self) -> None:
        job = run(build_xlsx(dataset.ROWS))

        assert pipeline.run_import_job(job.pk) is None

    def test_interrupted_job_is_restarted_from_scratch(self) -> None:
        job = make_job(build_xlsx([*dataset.ORD_1, invalid_row(1)]))
        ImportJob.objects.filter(pk=job.pk).update(
            status=ImportJobStatus.PROCESSING, total_rows=100, imported_rows=50, failed_rows=7
        )
        ImportRowError.objects.create(job=job, row_number=99, errors={"quantity": ["старое"]})

        pipeline.run_import_job(job.pk)

        job.refresh_from_db()
        assert (job.status, job.total_rows, job.imported_rows, job.failed_rows) == (
            ImportJobStatus.COMPLETED,
            3,
            2,
            1,
        )
        assert list(
            ImportRowError.objects.filter(job=job).values_list("row_number", flat=True)
        ) == [4]


class TestFailures:
    @pytest.fixture
    def failing_writer(self, monkeypatch: pytest.MonkeyPatch) -> Callable[[int], None]:
        """Подменяет запись чанка: падает на вызове с номером `fail_on` (с 1)."""

        def install(fail_on: int) -> None:
            calls = {"count": 0}
            original = writer.write_order_rows

            def write(rows: Any) -> None:
                calls["count"] += 1
                if calls["count"] == fail_on:
                    raise RuntimeError("database is on fire")
                original(rows)

            monkeypatch.setattr(strategies, "write_order_rows", write)

        return install

    def test_unexpected_error_fails_job_with_generic_message(
        self, failing_writer: Callable[[int], None]
    ) -> None:
        failing_writer(1)

        job = run(build_xlsx(dataset.ROWS))

        assert job.status == ImportJobStatus.FAILED
        assert job.error_message == pipeline.UNEXPECTED_ERROR_MESSAGE
        assert job.finished_at is not None

    def test_skip_policy_keeps_chunks_committed_before_failure(
        self, settings: Settings, failing_writer: Callable[[int], None]
    ) -> None:
        settings.IMPORT_CHUNK_SIZE = 2
        failing_writer(2)

        job = run(build_xlsx(dataset.ROWS))

        assert job.status == ImportJobStatus.FAILED
        assert job.imported_rows == 2
        assert list(Order.objects.values_list("number", flat=True)) == ["ORD-1"]

    def test_abort_policy_rolls_back_everything_on_failure_while_writing(
        self, settings: Settings, failing_writer: Callable[[int], None]
    ) -> None:
        settings.IMPORT_ERROR_POLICY = "abort_on_error"
        settings.IMPORT_CHUNK_SIZE = 2
        failing_writer(3)

        job = run(build_xlsx(dataset.ROWS))

        assert job.status == ImportJobStatus.FAILED
        assert job.imported_rows == 0
        assert not Order.objects.exists()

    def test_policy_is_fixed_when_job_is_created(self, settings: Settings) -> None:
        settings.IMPORT_ERROR_POLICY = "abort_on_error"
        job = make_job(build_xlsx([*dataset.ORD_1, invalid_row(1)]))
        settings.IMPORT_ERROR_POLICY = "skip_invalid_rows"

        pipeline.run_import_job(job.pk)

        job.refresh_from_db()
        assert job.error_policy == "abort_on_error"
        assert job.status == ImportJobStatus.FAILED


class TestUploadValidation:
    def test_overlong_file_name_is_truncated_not_rejected(self) -> None:
        """Django обрезает имя загруженного файла до 255 символов с сохранением расширения."""
        name = "x" * 300 + ".xlsx"
        file = SimpleUploadedFile(name, build_xlsx(dataset.ORD_1))

        response = APIClient().post("/api/v1/imports/", {"file": file}, format="multipart")

        assert response.status_code == 202
        stored_name = ImportJob.objects.get().original_file_name
        assert len(stored_name) == 255
        assert stored_name.endswith(".xlsx")


class TestRowsBeyondDatabaseLimits:
    def test_are_reported_as_row_errors_instead_of_failing_the_job(self) -> None:
        huge_line = row("ORD-HUGE", datetime(2026, 1, 1), "new", ANNA, PHONE, 20_000_000, 50_000)
        long_email = row(
            "ORD-MAIL", datetime(2026, 1, 1), "new", ("C-9", "Ира", "a" * 64 + "@" + "b" * 63 + "."
            + "c" * 63 + "." + "d" * 59 + ".com", ""), PHONE, 1, 100,
        )  # fmt: skip

        job = run(build_xlsx([*dataset.ORD_1, huge_line, long_email]))

        assert job.status == ImportJobStatus.COMPLETED
        assert (job.imported_rows, job.failed_rows) == (2, 2)
        assert list(Order.objects.values_list("number", flat=True)) == ["ORD-1"]


class TestUnreadableDates:
    """`timestamptz` хранит годы, которых нет в `datetime`: записать можно, прочитать — нет."""

    def test_do_not_break_reading_after_import(self, api_client: APIClient) -> None:
        after_year_9999 = row("ORD-Y10K", "9999-12-31T23:59:59-12:00", "new", ANNA, PHONE, 1, 100)
        before_christ = row("ORD-BC", "0001-01-01T00:00:00+14:00", "new", ANNA, PHONE, 1, 100)

        job = run(build_xlsx([*dataset.ORD_1, after_year_9999, before_christ]))

        assert (job.status, job.imported_rows, job.failed_rows) == ("completed", 2, 2)
        for url in ("/api/v1/orders/", "/api/v1/analytics/revenue-by-period/"):
            assert api_client.get(url).status_code == 200


class TestWorkerLoss:
    """Замечание 3 ревью: задача не должна теряться при гибели процесса воркера
    и не должна зацикливаться, если процесс гибнет на каждой попытке."""

    def test_task_is_requeued_when_worker_process_dies(self) -> None:
        from apps.imports.tasks import run_import_job_task

        assert run_import_job_task.acks_late is True
        assert run_import_job_task.reject_on_worker_lost is True

    def test_each_processing_attempt_is_counted(self) -> None:
        job = run(build_xlsx(dataset.ORD_1))

        assert job.attempts == 1

    def test_job_interrupted_too_many_times_fails_instead_of_looping(self) -> None:
        job = make_job(build_xlsx(dataset.ORD_1))
        ImportJob.objects.filter(pk=job.pk).update(
            status=ImportJobStatus.PROCESSING, attempts=pipeline.MAX_PROCESSING_ATTEMPTS
        )

        pipeline.run_import_job(job.pk)

        job.refresh_from_db()
        assert job.status == ImportJobStatus.FAILED
        assert "прервалась" in job.error_message
        assert job.finished_at is not None
        assert not Order.objects.exists()


def with_sheet_xml(content: bytes, pattern: bytes, replacement: bytes) -> bytes:
    """Заменяет фрагменты XML первого листа: openpyxl сам такие файлы не запишет."""
    source = zipfile.ZipFile(io.BytesIO(content))
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            data = source.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data, replaced = re.subn(pattern, replacement, data)
                assert replaced
            target.writestr(item, data)
    return result.getvalue()


def with_sheet_dimension(content: bytes, ref: str) -> bytes:
    """Подменяет `<dimension ref>` листа — так пишут файлы некоторые программы."""
    return with_sheet_xml(content, rb'<dimension ref="[^"]*"', f'<dimension ref="{ref}"'.encode())


def with_row_number(content: bytes, old: int, new: int) -> bytes:
    """Переносит строку листа `old` на номер `new`, оставляя между ними пропуск."""
    return with_sheet_xml(
        content, rf'(<row r="|<c r="[A-Z]+){old}"'.encode(), rf'\g<1>{new}"'.encode()
    )


class TestWrongSheetDimension:
    """Замечание 4 ревью: read_only-режим openpyxl доверяет `<dimension>` и обрезает данные."""

    @pytest.mark.parametrize("ref", ["A1", "A1:L1", "A1:B3"])
    def test_reader_ignores_declared_dimension(self, ref: str) -> None:
        content = with_sheet_dimension(build_xlsx(dataset.ROWS), ref)

        with get_reader("x.xlsx").open(io.BytesIO(content)) as table:
            header, rows = table.header, list(table.rows)

        assert header == dataset.HEADERS
        assert len(rows) == len(dataset.ROWS)
        assert rows[-1].values == dataset.ROWS[-1]

    def test_import_of_such_file_is_complete(self) -> None:
        job = run(with_sheet_dimension(build_xlsx(dataset.ROWS), "A1"))

        assert job.status == ImportJobStatus.COMPLETED
        assert job.imported_rows == len(dataset.ROWS)


class TestSparseRows:
    """openpyxl отдаёт и пропущенные строки: огромный номер строки — это миллиарды пустых."""

    def test_gap_within_sheet_limits_is_skipped(self) -> None:
        content = with_row_number(build_xlsx(dataset.ORD_1), old=3, new=5000)

        with get_reader("x.xlsx").open(io.BytesIO(content)) as table:
            assert [r.number for r in table.rows] == [2, 5000]

    def test_row_beyond_sheet_limit_fails_job_quickly(self) -> None:
        content = with_row_number(build_xlsx(dataset.ORD_1), old=3, new=20_000_000)
        started = time.perf_counter()

        job = run(content)

        assert time.perf_counter() - started < 2
        assert job.status == ImportJobStatus.FAILED
        assert "1048576" in job.error_message
        assert not Order.objects.exists()


def import_lock_is_available(*, shared: bool) -> bool:
    """Пробует взять блокировку записи импорта из **другого** соединения с БД."""
    from django.db import connections

    from apps.imports.locks import IMPORT_WRITE_LOCK_ID

    other = connections.create_connection("default")
    try:
        with other.cursor() as cursor:
            function = "pg_try_advisory_xact_lock_shared" if shared else "pg_try_advisory_xact_lock"
            cursor.execute(f"SELECT {function}(%s)", [IMPORT_WRITE_LOCK_ID])
            return bool(cursor.fetchone()[0])
    finally:
        other.close()


class TestConcurrentImportsLocking:
    """Замечание 5 ревью: длинная транзакция abort_on_error берёт блокировки строк не в
    глобальном порядке (ключи отсортированы только внутри чанка) и может взаимно
    заблокироваться с параллельным импортом. Поэтому запись импортов согласована
    advisory-блокировкой: abort_on_error — эксклюзивно, чанки skip_invalid_rows — разделяемо."""

    @pytest.fixture
    def observe_lock_during_write(self, monkeypatch: pytest.MonkeyPatch) -> list[tuple[bool, bool]]:
        observed: list[tuple[bool, bool]] = []
        original = writer.write_order_rows

        def write(rows: Any) -> None:
            observed.append(
                (import_lock_is_available(shared=True), import_lock_is_available(shared=False))
            )
            original(rows)

        monkeypatch.setattr(strategies, "write_order_rows", write)
        return observed

    def test_abort_policy_writes_under_exclusive_lock(
        self, settings: Settings, observe_lock_during_write: list[tuple[bool, bool]]
    ) -> None:
        settings.IMPORT_ERROR_POLICY = "abort_on_error"
        settings.IMPORT_CHUNK_SIZE = 4

        job = run(build_xlsx(dataset.ROWS))

        assert job.status == ImportJobStatus.COMPLETED
        assert observe_lock_during_write == [(False, False)] * 3

    def test_skip_policy_chunks_share_the_lock(
        self, settings: Settings, observe_lock_during_write: list[tuple[bool, bool]]
    ) -> None:
        settings.IMPORT_CHUNK_SIZE = 4

        job = run(build_xlsx(dataset.ROWS))

        assert job.status == ImportJobStatus.COMPLETED
        assert observe_lock_during_write == [(True, False)] * 3


ORDERED_AT = datetime(2026, 1, 10, 10, 0)


class TestWholeOrderSkipping:
    """skip_invalid_rows отклоняет заказ целиком, если в нём есть невалидная строка:
    частично сохранённый заказ молча искажал бы выручку и средний чек (ADR-0004)."""

    def test_order_with_invalid_row_is_not_saved_partially(self) -> None:
        broken_ord_2 = row("ORD-2", datetime(2026, 1, 15, 12, 30), "paid", BORIS, SHIRT, 0, 1200)

        job = run(build_xlsx([*dataset.ORD_1, *dataset.ORD_2, broken_ord_2]))

        assert job.status == ImportJobStatus.COMPLETED
        assert (job.total_rows, job.imported_rows, job.failed_rows, job.skipped_rows) == (
            5,
            2,
            1,
            2,
        )
        assert list(Order.objects.values_list("number", flat=True)) == ["ORD-1"]
        assert list(
            ImportRowError.objects.filter(job=job).values_list("row_number", flat=True)
        ) == [6]

    def test_previously_saved_version_of_order_is_left_untouched(self) -> None:
        run(build_xlsx(dataset.ORD_1))
        changed = [
            row("ORD-1", ORDERED_AT, "delivered", ANNA, PHONE, 5, 50000),
            row("ORD-1", ORDERED_AT, "delivered", ANNA, CABLE, 0, 500),
        ]

        job = run(build_xlsx(changed))

        assert (job.imported_rows, job.failed_rows, job.skipped_rows) == (0, 1, 1)
        quantities = dict(OrderItem.objects.values_list("product__sku", "quantity"))
        assert quantities == {"SKU-PHONE": 1, "SKU-CABLE": 2}

    def test_order_split_across_chunks_is_skipped_entirely(self, settings: Settings) -> None:
        settings.IMPORT_CHUNK_SIZE = 1  # битая строка заказа — в последнем чанке
        broken = row("ORD-1", ORDERED_AT, "delivered", ANNA, SHIRT, 0, 1200)

        job = run(build_xlsx([*dataset.ORD_1, broken]))

        assert (job.imported_rows, job.failed_rows, job.skipped_rows) == (0, 1, 2)
        assert not Order.objects.exists()

    def test_invalid_row_without_order_number_rejects_only_itself(self) -> None:
        without_number = (None, *dataset.ORD_6[0][1:])

        job = run(build_xlsx([*dataset.ORD_1, without_number]))

        assert (job.imported_rows, job.failed_rows, job.skipped_rows) == (2, 1, 0)
        assert list(Order.objects.values_list("number", flat=True)) == ["ORD-1"]


class TestConcurrentAbortImports:
    """Регрессия замечания 5 ревью (сценарий из пробы сессии «Анализ репозитория»): два
    импорта abort_on_error пишут одни и те же товары в обратном порядке. Без блокировки
    записи каждый держал бы строку, нужную другому, и PostgreSQL прервал бы один из них."""

    @pytest.mark.django_db(transaction=True)
    def test_do_not_deadlock(self, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
        settings.IMPORT_ERROR_POLICY = "abort_on_error"
        settings.IMPORT_CHUNK_SIZE = 1
        sku_a, sku_b = ("SKU-A", "A", "Кат-X"), ("SKU-B", "B", "Кат-Y")
        vera = ("C-3", "Вера", "", "")
        jobs = [
            make_job(build_xlsx([row("O-1", ORDERED_AT, "new", ANNA, sku_a, 1, 1),
                                 row("O-1", ORDERED_AT, "new", ANNA, sku_b, 1, 1)])),
            make_job(build_xlsx([row("O-2", ORDERED_AT, "new", vera, sku_b, 1, 1),
                                 row("O-2", ORDERED_AT, "new", vera, sku_a, 1, 1)])),
        ]  # fmt: skip
        barrier = threading.Barrier(2)
        calls = threading.local()
        original = writer.write_order_rows

        def write(rows: Any) -> None:
            original(rows)
            calls.count = getattr(calls, "count", 0) + 1
            if calls.count == 1:
                # Пытаемся свести оба импорта после первого чанка, когда каждый держит
                # блокировку своей первой строки. С блокировкой записи второй импорт ждёт
                # её и к барьеру не приходит — барьер истекает, оба идут дальше по очереди.
                with contextlib.suppress(threading.BrokenBarrierError):
                    barrier.wait(timeout=2)

        def work(job_id: Any) -> None:
            try:
                pipeline.run_import_job(job_id)
            finally:
                connection.close()

        monkeypatch.setattr(strategies, "write_order_rows", write)
        threads = [threading.Thread(target=work, args=(job.pk,)) for job in jobs]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)

        assert not any(thread.is_alive() for thread in threads)
        assert sorted(ImportJob.objects.values_list("status", "imported_rows")) == [
            (ImportJobStatus.COMPLETED, 2),
            (ImportJobStatus.COMPLETED, 2),
        ]
