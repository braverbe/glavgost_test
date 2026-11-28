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


def is_corrupted(values: tuple[object, ...]) -> bool:
    return (
        values[HEADERS.index("Количество")] == 0
        or values[HEADERS.index("Цена")] == "бесплатно"
        or values[HEADERS.index("Артикул")] is None
        or values[HEADERS.index("Дата заказа")] == "не дата"
        or values[HEADERS.index("Статус")] == "lost"
    )


def test_generated_file_is_importable(tmp_path: Path) -> None:
    path = tmp_path / "orders.xlsx"
    write_orders_file(path, rows=300, seed=1, invalid_ratio=0.05)
    rows = list(generate_order_rows(rows=300, seed=1, invalid_ratio=0.05))
    order_of = HEADERS.index("Номер заказа")
    rejected_orders = {values[order_of] for values in rows if is_corrupted(values)}
    expected_failed = sum(map(is_corrupted, rows))
    expected_skipped = sum(
        1 for values in rows if values[order_of] in rejected_orders and not is_corrupted(values)
    )

    call_command("import_orders", str(path))

    job = ImportJob.objects.get()
    assert job.status == ImportJobStatus.COMPLETED
    assert job.total_rows == 300
    assert job.failed_rows == expected_failed > 0
    assert job.skipped_rows == expected_skipped > 0
    assert job.imported_rows == 300 - expected_failed - expected_skipped
    assert not Order.objects.filter(number__in=rejected_orders).exists()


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
