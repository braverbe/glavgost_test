"""Management-команды: генерация файла и синхронный импорт."""

from pathlib import Path

import pytest
from django.core.management import CommandError, call_command
from pytest_django.fixtures import Settings

from apps.imports.models import ImportJob, ImportJobStatus
from apps.imports.sample_data import HEADERS, generate_order_rows, write_orders_file
from apps.orders.models import Order

pytestmark = pytest.mark.django_db


def test_generator_is_deterministic_and_respects_row_count() -> None:
    first = list(generate_order_rows(rows=50, seed=7))
    second = list(generate_order_rows(rows=50, seed=7))

    assert first == second
    assert len(first) == 50
    assert all(len(values) == len(HEADERS) for values in first)


def test_generated_file_is_importable(tmp_path: Path) -> None:
    path = tmp_path / "orders.xlsx"
    write_orders_file(path, rows=300, seed=1, invalid_ratio=0.05)
    expected_invalid = sum(
        1
        for values in generate_order_rows(rows=300, seed=1, invalid_ratio=0.05)
        if values[HEADERS.index("Количество")] == 0
        or values[HEADERS.index("Цена")] == "бесплатно"
        or values[HEADERS.index("Артикул")] is None
        or values[HEADERS.index("Дата заказа")] == "не дата"
        or values[HEADERS.index("Статус")] == "lost"
    )

    call_command("import_orders", str(path))

    job = ImportJob.objects.get()
    assert job.status == ImportJobStatus.COMPLETED
    assert job.total_rows == 300
    assert job.failed_rows == expected_invalid > 0
    assert job.imported_rows == 300 - expected_invalid
    assert Order.objects.exists()


def test_import_command_rejects_unsupported_file(tmp_path: Path) -> None:
    path = tmp_path / "orders.csv"
    path.write_text("order_number\nORD-1\n")

    with pytest.raises(CommandError, match="формат"):
        call_command("import_orders", str(path))


def test_import_command_fails_when_job_fails(tmp_path: Path, settings: Settings) -> None:
    settings.IMPORT_ERROR_POLICY = "abort_on_error"
    path = tmp_path / "orders.xlsx"
    write_orders_file(path, rows=100, seed=1, invalid_ratio=0.2)

    with pytest.raises(CommandError, match="данные не сохранены"):
        call_command("import_orders", str(path))

    assert not Order.objects.exists()
