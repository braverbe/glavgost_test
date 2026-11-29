"""Импорт файла: загрузка, жизненный цикл задачи, формат файла, политики ошибок, идемпотентность.

Контракт: docs/import.md, docs/api.md#импорт.
"""

import uuid
from datetime import date, datetime

import pytest
from pytest_django.fixtures import Settings
from rest_framework.test import APIClient

from tests.acceptance import dataset
from tests.acceptance.client import (
    API,
    IMPORTS_URL,
    build_xlsx,
    build_zip_that_is_not_xlsx,
    error_attrs,
    error_codes,
    order_detail,
    results,
    upload,
)
from tests.acceptance.conftest import ImportFile
from tests.acceptance.dataset import ANNA, CABLE, PHONE, VERA, row

pytestmark = [pytest.mark.acceptance, pytest.mark.django_db(transaction=True)]

JOB_FIELDS = {
    "id",
    "status",
    "error_policy",
    "original_file_name",
    "total_rows",
    "imported_rows",
    "failed_rows",
    "error_message",
    "created_at",
    "started_at",
    "finished_at",
}


def counts(api_client: APIClient) -> dict[str, int]:
    """Сколько сущностей каждого типа сейчас в системе (через публичное API)."""
    return {
        resource: api_client.get(f"{API}/{resource}/").json()["count"]
        for resource in ("orders", "products", "categories", "customers")
    }


NOTHING = {"orders": 0, "products": 0, "categories": 0, "customers": 0}


# =============================================================================== upload


class TestUpload:
    def test_accepts_file_and_points_to_created_job(self, api_client: APIClient) -> None:
        response = upload(api_client, build_xlsx(dataset.ROWS), filename="история заказов.xlsx")

        assert response.status_code == 202
        body = response.json()
        assert body.keys() >= JOB_FIELDS
        assert str(uuid.UUID(body["id"])) == body["id"]
        assert body["original_file_name"] == "история заказов.xlsx"
        assert response.headers["Location"].endswith(f"{IMPORTS_URL}{body['id']}/")

    def test_rejects_request_without_file(self, api_client: APIClient) -> None:
        response = api_client.post(IMPORTS_URL, {}, format="multipart")

        assert response.status_code == 400
        assert error_attrs(response) == ["file"]
        assert error_codes(response) == ["required"]

    def test_rejects_file_with_wrong_extension(self, api_client: APIClient) -> None:
        response = upload(api_client, build_xlsx(dataset.ROWS), filename="orders.csv")

        assert response.status_code == 400
        assert error_attrs(response) == ["file"]
        assert error_codes(response) == ["invalid_extension"]

    def test_rejects_file_whose_content_is_not_xlsx(self, api_client: APIClient) -> None:
        response = upload(api_client, b"order_number;quantity\nORD-1;1\n")

        assert response.status_code == 400
        assert error_attrs(response) == ["file"]
        assert error_codes(response) == ["invalid_file_format"]

    def test_rejects_file_larger_than_configured_limit(
        self, api_client: APIClient, settings: Settings
    ) -> None:
        settings.IMPORT_MAX_FILE_SIZE_MB = 1
        too_large = b"PK\x03\x04" + b"0" * (1024 * 1024)

        response = upload(api_client, too_large)

        assert response.status_code == 400
        assert error_attrs(response) == ["file"]
        assert error_codes(response) == ["file_too_large"]

    def test_rejected_upload_does_not_create_job(self, api_client: APIClient) -> None:
        upload(api_client, b"not a zip")

        assert api_client.get(IMPORTS_URL).json()["count"] == 0


# =========================================================================== job status


class TestJobStatus:
    def test_completed_job_reports_counters_and_timestamps(
        self, imported_dataset: dict[str, object]
    ) -> None:
        job = imported_dataset

        assert job["status"] == "completed"
        assert job["error_policy"] == "skip_invalid_rows"
        assert job["total_rows"] == 10
        assert job["imported_rows"] == 10
        assert job["failed_rows"] == 0
        assert job["error_message"] == ""
        assert job["started_at"] is not None
        assert job["finished_at"] is not None

    def test_jobs_are_listed_newest_first(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        first = import_file(build_xlsx(dataset.ORD_1))
        second = import_file(build_xlsx(dataset.ORD_2))

        body = api_client.get(IMPORTS_URL).json()

        assert body["count"] == 2
        assert [job["id"] for job in body["results"]] == [second["id"], first["id"]]

    @pytest.mark.parametrize("job_id", [str(uuid.uuid4()), "not-a-uuid"])
    def test_unknown_job_returns_404(self, api_client: APIClient, job_id: str) -> None:
        response = api_client.get(f"{IMPORTS_URL}{job_id}/")

        assert response.status_code == 404
        assert response.json()["type"] == "client_error"

    def test_errors_of_unknown_job_return_404(self, api_client: APIClient) -> None:
        response = api_client.get(f"{IMPORTS_URL}{uuid.uuid4()}/errors/")

        assert response.status_code == 404
        assert response.json()["type"] == "client_error"


# ========================================================================== file format


class TestFileFormat:
    def test_imports_all_entities_from_flat_rows(
        self, api_client: APIClient, imported_dataset: dict[str, object]
    ) -> None:
        assert counts(api_client) == {
            "orders": dataset.ORDERS_COUNT,
            "products": dataset.PRODUCTS_COUNT,
            "categories": dataset.CATEGORIES_COUNT,
            "customers": dataset.CUSTOMERS_COUNT,
        }

    def test_matches_headers_by_alias_in_any_order_and_ignores_extra_columns(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        headers = (
            "  цена ",
            "Комментарий",
            "КОЛИЧЕСТВО",
            "Категория",
            "Товар",
            "Артикул",
            "Город",
            "Email",
            "Покупатель",
            "ID покупателя",
            "Статус",
            "Дата   заказа",
            "Номер заказа",
        )
        values = (500, "позвонить заранее", 2, "Электроника", "USB-кабель", "SKU-CABLE",
                  "Москва", "anna@example.com", "Анна Смирнова", "C-1", "delivered",
                  datetime(2026, 1, 10, 10, 0), "ORD-1")  # fmt: skip

        job = import_file(build_xlsx([values], headers=headers))

        assert job["status"] == "completed", job
        order = order_detail(api_client, "ORD-1")
        assert order["customer"]["external_id"] == "C-1"
        assert order["items"][0]["product"]["sku"] == "SKU-CABLE"
        assert order["items"][0]["quantity"] == 2
        assert order["total_amount"] == "1000.00"

    def test_accepts_lenient_value_formats(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        values = [
            # дата строкой с часовым поясом, статус в верхнем регистре, числа строками,
            # цена с запятой, числовые идентификаторы, пробелы по краям, пустые email и город
            ("ORD-1", "2026-01-10T13:00:00+03:00", "DELIVERED", 1001, "  Анна  ", None, None,
             12345, "Смартфон X", "Электроника", "2", "500,50"),
            # только дата → полночь UTC; количество 3.0 — целое
            ("ORD-2", date(2026, 1, 15), "paid", "C-2", "Борис", "boris@example.com", "Казань",
             "SKU-BOOK-1", "Чистый код", "Книги", 3.0, 1500),
        ]  # fmt: skip

        job = import_file(build_xlsx(values))

        assert job["status"] == "completed", job
        assert job["failed_rows"] == 0, job

        first = order_detail(api_client, "ORD-1")
        assert first["ordered_at"] == "2026-01-10T10:00:00Z"
        assert first["status"] == "delivered"
        assert first["customer"]["external_id"] == "1001"
        assert first["customer"]["name"] == "Анна"
        assert first["items"][0]["product"]["sku"] == "12345"
        assert first["items"][0]["quantity"] == 2
        assert first["items"][0]["unit_price"] == "500.50"
        assert first["total_amount"] == "1001.00"

        customer = next(
            c for c in results(api_client, f"{API}/customers/") if c["external_id"] == "1001"
        )
        assert customer["email"] == ""
        assert customer["city"] == ""

        second = order_detail(api_client, "ORD-2")
        assert second["ordered_at"] == "2026-01-15T00:00:00Z"
        assert second["items"][0]["quantity"] == 3

    def test_skips_blank_rows_without_counting_them(self, import_file: ImportFile) -> None:
        blank = (None,) * len(dataset.HEADERS)

        job = import_file(build_xlsx([*dataset.ORD_1, blank, blank, *dataset.ORD_6]))

        assert job["status"] == "completed", job
        assert job["total_rows"] == 3
        assert job["imported_rows"] == 3

    def test_header_only_file_completes_with_zero_rows(self, import_file: ImportFile) -> None:
        job = import_file(build_xlsx([]))

        assert job["status"] == "completed", job
        assert job["total_rows"] == 0

    def test_missing_required_columns_fail_the_job(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        headers = [h for h in dataset.HEADERS if h not in {"unit_price", "product_sku"}]
        rows = [[v for h, v in zip(dataset.HEADERS, r, strict=True) if h in headers]
                for r in dataset.ROWS]  # fmt: skip

        job = import_file(build_xlsx(rows, headers=headers))

        assert job["status"] == "failed"
        assert "unit_price" in job["error_message"]
        assert "product_sku" in job["error_message"]
        assert job["imported_rows"] == 0
        assert counts(api_client) == NOTHING

    def test_two_columns_mapped_to_same_field_fail_the_job(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        headers = (*dataset.HEADERS, "Артикул")
        rows = [(*r, "SKU-OTHER") for r in dataset.ORD_1]

        job = import_file(build_xlsx(rows, headers=headers))

        assert job["status"] == "failed"
        assert "product_sku" in job["error_message"]
        assert counts(api_client) == NOTHING

    def test_workbook_without_any_rows_fails_the_job(self, import_file: ImportFile) -> None:
        job = import_file(build_xlsx([], headers=None))

        assert job["status"] == "failed"
        assert job["error_message"] != ""

    def test_zip_that_is_not_a_workbook_fails_the_job(self, import_file: ImportFile) -> None:
        job = import_file(build_zip_that_is_not_xlsx())

        assert job["status"] == "failed"
        assert job["error_message"] != ""


# ======================================================================= error policies

VALID_HEAD = dataset.ORD_1  # строки 2-3
INVALID_ROWS = [  # строки 4-11: (строка файла, ожидаемые поля с ошибками)
    (row("ORD-BAD-1", datetime(2026, 1, 1), "new", ANNA, PHONE, 0, 100), {"quantity"}),
    (row("ORD-BAD-2", datetime(2026, 1, 1), "new", ANNA, PHONE, 1, -1), {"unit_price"}),
    (row("ORD-BAD-3", "вчера", "new", ANNA, PHONE, 1, 100), {"ordered_at"}),
    (row("ORD-BAD-4", datetime(2026, 1, 1), "new", ANNA, (None, "Товар", "Книги"), 1, 100),
     {"product_sku"}),
    (row("ORD-BAD-5", datetime(2026, 1, 1), "lost", ANNA, PHONE, 1, 100), {"status"}),
    (row("ORD-BAD-6", datetime(2026, 1, 1), "new", ANNA, PHONE, 2.5, 100), {"quantity"}),
    (row("ORD-BAD-7", datetime(2026, 1, 1), "new", ("C-9", "Ира", "not-an-email", ""), PHONE,
         1, 100), {"customer_email"}),
    (row("ORD-BAD-8", datetime(2026, 1, 1), "new", ANNA, PHONE, "abc", "12.345"),
     {"quantity", "unit_price"}),
]  # fmt: skip
VALID_TAIL = dataset.ORD_6  # строка 12
FILE_WITH_INVALID_ROWS = [*VALID_HEAD, *(r for r, _ in INVALID_ROWS), *VALID_TAIL]
EXPECTED_ERRORS = {number: fields for number, (_, fields) in enumerate(INVALID_ROWS, start=4)}


def row_errors(api_client: APIClient, job_id: str) -> dict[int, set[str]]:
    items = results(api_client, f"{IMPORTS_URL}{job_id}/errors/")
    assert [item["row_number"] for item in items] == sorted(item["row_number"] for item in items)
    return {item["row_number"]: set(item["errors"]) for item in items}


class TestSkipInvalidRowsPolicy:
    def test_saves_valid_rows_and_reports_invalid_ones(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        job = import_file(build_xlsx(FILE_WITH_INVALID_ROWS))

        assert job["status"] == "completed"
        assert job["error_policy"] == "skip_invalid_rows"
        assert job["total_rows"] == 11
        assert job["imported_rows"] == 3
        assert job["failed_rows"] == 8
        assert sorted(o["number"] for o in results(api_client, f"{API}/orders/")) == [
            "ORD-1",
            "ORD-6",
        ]
        assert row_errors(api_client, job["id"]) == EXPECTED_ERRORS

    def test_row_numbers_account_for_blank_rows(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        blank = (None,) * len(dataset.HEADERS)
        invalid, fields = INVALID_ROWS[0]

        job = import_file(build_xlsx([*dataset.ORD_1, blank, invalid]))

        assert row_errors(api_client, job["id"]) == {5: fields}


class TestAbortOnErrorPolicy:
    @pytest.fixture(autouse=True)
    def _abort_policy(self, settings: Settings) -> None:
        settings.IMPORT_ERROR_POLICY = "abort_on_error"

    def test_saves_nothing_and_reports_all_invalid_rows(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        job = import_file(build_xlsx(FILE_WITH_INVALID_ROWS))

        assert job["status"] == "failed"
        assert job["error_policy"] == "abort_on_error"
        assert job["total_rows"] == 11
        assert job["imported_rows"] == 0
        assert job["failed_rows"] == 8
        assert counts(api_client) == NOTHING
        assert row_errors(api_client, job["id"]) == EXPECTED_ERRORS

    def test_is_atomic_across_chunks(
        self, api_client: APIClient, import_file: ImportFile, settings: Settings
    ) -> None:
        settings.IMPORT_CHUNK_SIZE = 2
        invalid, _ = INVALID_ROWS[0]

        job = import_file(build_xlsx([*dataset.ROWS, invalid]))

        assert job["status"] == "failed"
        assert counts(api_client) == NOTHING

    def test_imports_valid_file_completely(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        job = import_file(build_xlsx(dataset.ROWS))

        assert job["status"] == "completed"
        assert job["imported_rows"] == 10
        assert counts(api_client)["orders"] == dataset.ORDERS_COUNT


# ============================================================ idempotency & updates


class TestIdempotency:
    def test_reimporting_same_file_creates_no_duplicates(
        self, api_client: APIClient, import_file: ImportFile, imported_dataset: dict[str, object]
    ) -> None:
        before = counts(api_client)

        job = import_file(build_xlsx(dataset.ROWS))

        assert job["status"] == "completed"
        assert counts(api_client) == before
        assert len(order_detail(api_client, "ORD-1")["items"]) == 2
        summary = api_client.get(f"{API}/analytics/summary/").json()
        assert summary["total_revenue"] == dataset.SUMMARY["total_revenue"]

    def test_small_chunks_give_same_result(
        self, api_client: APIClient, import_file: ImportFile, settings: Settings
    ) -> None:
        settings.IMPORT_CHUNK_SIZE = 3  # заказы разрезаны между чанками

        job = import_file(build_xlsx(dataset.ROWS))

        assert job["status"] == "completed"
        assert job["imported_rows"] == 10
        assert counts(api_client)["orders"] == dataset.ORDERS_COUNT
        for number, total in dataset.ORDER_TOTALS.items():
            assert order_detail(api_client, number)["total_amount"] == total

    def test_later_import_updates_existing_entities(
        self, api_client: APIClient, import_file: ImportFile, imported_dataset: dict[str, object]
    ) -> None:
        renamed_cable = ("SKU-CABLE", "USB-кабель Type-C", "Электроника")
        updated = row("ORD-6", datetime(2026, 2, 21, 8, 0), "paid", VERA, renamed_cable, 3, 400)

        job = import_file(build_xlsx([updated]))

        assert job["status"] == "completed"
        order = order_detail(api_client, "ORD-6")
        assert order["status"] == "paid"
        assert order["ordered_at"] == "2026-02-21T08:00:00Z"
        assert len(order["items"]) == 1
        assert order["items"][0]["quantity"] == 3
        assert order["items"][0]["unit_price"] == "400.00"
        assert order["total_amount"] == "1200.00"
        # товар общий: новое имя видно и в других заказах
        cable_in_ord_1 = next(
            item for item in order_detail(api_client, "ORD-1")["items"]
            if item["product"]["sku"] == "SKU-CABLE"
        )  # fmt: skip
        assert cable_in_ord_1["product"]["name"] == "USB-кабель Type-C"
        assert counts(api_client)["orders"] == dataset.ORDERS_COUNT

    def test_repeated_position_in_file_is_replaced_not_summed(
        self, api_client: APIClient, import_file: ImportFile
    ) -> None:
        when = datetime(2026, 1, 10, 10, 0)
        rows = [
            row("ORD-1", when, "delivered", ANNA, PHONE, 1, 50000),
            row("ORD-1", when, "delivered", ANNA, CABLE, 2, 500),
            row("ORD-1", when, "delivered", ANNA, CABLE, 5, 450),
        ]

        job = import_file(build_xlsx(rows))

        assert job["status"] == "completed"
        items = {i["product"]["sku"]: i for i in order_detail(api_client, "ORD-1")["items"]}
        assert set(items) == {"SKU-PHONE", "SKU-CABLE"}
        assert items["SKU-CABLE"]["quantity"] == 5
        assert items["SKU-CABLE"]["unit_price"] == "450.00"

    def test_import_does_not_delete_positions_missing_from_new_file(
        self, api_client: APIClient, import_file: ImportFile, imported_dataset: dict[str, object]
    ) -> None:
        only_phone = dataset.ORD_1[:1]

        import_file(build_xlsx(only_phone))

        assert len(order_detail(api_client, "ORD-1")["items"]) == 2
