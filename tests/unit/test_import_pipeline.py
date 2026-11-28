"""Ридер XLSX и выполнение задачи импорта: политики, повторная доставка, сбои."""

import io
from collections.abc import Callable
from datetime import datetime
from typing import Any

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from pytest_django.fixtures import Settings
from rest_framework.test import APIClient

from apps.imports import pipeline, strategies, writer
from apps.imports.exceptions import UnreadableFileError
from apps.imports.models import ImportJob, ImportJobStatus, ImportRowError
from apps.imports.readers import get_reader
from apps.imports.services import create_import_job
from apps.orders.models import Order
from tests.acceptance import dataset
from tests.acceptance.client import build_xlsx, build_zip_that_is_not_xlsx
from tests.acceptance.dataset import ANNA, PHONE, row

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
