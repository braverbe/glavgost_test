"""Чтение сохранённых данных: заказы, товары, категории, покупатели.

Контракт: docs/api.md#данные.
"""

from collections.abc import Callable
from typing import Any

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from pytest_django.fixtures import Settings
from rest_framework.test import APIClient

from tests.acceptance import dataset
from tests.acceptance.client import API, id_by, numbers, order_detail, results

pytestmark = [
    pytest.mark.acceptance,
    pytest.mark.django_db(transaction=True),
    pytest.mark.usefixtures("imported_dataset"),
]

ORDERS_URL = f"{API}/orders/"
PRODUCTS_URL = f"{API}/products/"
CATEGORIES_URL = f"{API}/categories/"
CUSTOMERS_URL = f"{API}/customers/"


def queries_count(request: Callable[[], Any]) -> int:
    with CaptureQueriesContext(connection) as context:
        response = request()
    assert response.status_code == 200
    return len(context.captured_queries)


# =============================================================================== orders


class TestOrdersList:
    def test_returns_orders_newest_first_with_totals(self, api_client: APIClient) -> None:
        orders = results(api_client, ORDERS_URL)

        assert numbers(orders) == dataset.ORDERS_NEWEST_FIRST
        ord_1 = next(o for o in orders if o["number"] == "ORD-1")
        assert ord_1 == {
            "id": ord_1["id"],
            "number": "ORD-1",
            "status": "delivered",
            "ordered_at": "2026-01-10T10:00:00Z",
            "customer": {
                "id": ord_1["customer"]["id"],
                "external_id": "C-1",
                "name": "Анна Смирнова",
            },
            "items_count": 2,
            "total_amount": "51000.00",
        }
        assert {o["number"]: o["total_amount"] for o in orders} == dataset.ORDER_TOTALS
        assert {o["number"]: o["items_count"] for o in orders} == dataset.ORDER_ITEMS_COUNT

    def test_filters_by_status(self, api_client: APIClient) -> None:
        assert numbers(results(api_client, ORDERS_URL, status="cancelled")) == ["ORD-5"]

    def test_filters_by_customer(self, api_client: APIClient) -> None:
        vera_id = id_by(api_client, CUSTOMERS_URL, "external_id", "C-3")

        assert numbers(results(api_client, ORDERS_URL, customer=vera_id)) == ["ORD-6", "ORD-4"]

    def test_filters_by_category_without_duplicates(self, api_client: APIClient) -> None:
        books_id = id_by(api_client, CATEGORIES_URL, "name", "Книги")

        # в ORD-2 две книги, но заказ должен попасть в выдачу один раз
        assert numbers(results(api_client, ORDERS_URL, category=books_id)) == ["ORD-4", "ORD-2"]

    def test_filters_by_inclusive_date_range(self, api_client: APIClient) -> None:
        assert numbers(results(api_client, ORDERS_URL, date_to="2026-01-15")) == [
            "ORD-2",  # 2026-01-15 12:30 — граница включительно
            "ORD-1",
        ]
        assert numbers(
            results(api_client, ORDERS_URL, date_from="2026-01-15", date_to="2026-02-05")
        ) == ["ORD-4", "ORD-3", "ORD-2"]

    def test_orders_by_total_amount(self, api_client: APIClient) -> None:
        ascending = numbers(results(api_client, ORDERS_URL, ordering="total_amount"))
        descending = numbers(results(api_client, ORDERS_URL, ordering="-total_amount"))

        assert ascending == dataset.ORDERS_BY_TOTAL_ASC
        assert descending == list(reversed(dataset.ORDERS_BY_TOTAL_ASC))

    def test_rejects_unknown_category(self, api_client: APIClient) -> None:
        response = api_client.get(ORDERS_URL, {"category": 999_999})

        assert response.status_code == 400
        assert response.json()["type"] == "validation_error"

    def test_paginates(self, api_client: APIClient) -> None:
        first = api_client.get(ORDERS_URL, {"page_size": 4}).json()
        second = api_client.get(ORDERS_URL, {"page_size": 4, "page": 2}).json()

        assert first["count"] == 6
        assert len(first["results"]) == 4
        assert first["next"] is not None
        assert first["previous"] is None
        assert numbers(first["results"] + second["results"]) == dataset.ORDERS_NEWEST_FIRST
        assert second["next"] is None

    def test_caps_page_size_at_configured_maximum(
        self, api_client: APIClient, settings: Settings
    ) -> None:
        settings.API_MAX_PAGE_SIZE = 3

        body = api_client.get(ORDERS_URL, {"page_size": 100}).json()

        assert len(body["results"]) == 3

    def test_query_count_does_not_depend_on_page_size(self, api_client: APIClient) -> None:
        one = queries_count(lambda: api_client.get(ORDERS_URL, {"page_size": 1}))
        all_ = queries_count(lambda: api_client.get(ORDERS_URL, {"page_size": 6}))

        assert one == all_


class TestOrderDetail:
    def test_returns_items_with_products_and_price_snapshot(self, api_client: APIClient) -> None:
        order = order_detail(api_client, "ORD-1")

        assert order["number"] == "ORD-1"
        assert order["total_amount"] == "51000.00"
        items = sorted(order["items"], key=lambda item: item["product"]["sku"])
        assert [{key: value for key, value in item.items() if key != "id"} for item in items] == [
            {
                "product": {
                    "id": items[0]["product"]["id"],
                    "sku": "SKU-CABLE",
                    "name": "USB-кабель",
                    "category": {
                        "id": items[0]["product"]["category"]["id"],
                        "name": "Электроника",
                    },
                },
                "quantity": 2,
                "unit_price": "500.00",
                "total_price": "1000.00",
            },
            {
                "product": {
                    "id": items[1]["product"]["id"],
                    "sku": "SKU-PHONE",
                    "name": "Смартфон X",
                    "category": {
                        "id": items[1]["product"]["category"]["id"],
                        "name": "Электроника",
                    },
                },
                "quantity": 1,
                "unit_price": "50000.00",
                "total_price": "50000.00",
            },
        ]

    def test_keeps_price_of_each_order(self, api_client: APIClient) -> None:
        """Цена кабеля в ORD-6 другая: цена — свойство продажи, а не товара."""
        cable_price_in_ord_6 = order_detail(api_client, "ORD-6")["items"][0]["unit_price"]

        assert cable_price_in_ord_6 == "450.00"

    def test_unknown_order_returns_404(self, api_client: APIClient) -> None:
        response = api_client.get(f"{ORDERS_URL}999999/")

        assert response.status_code == 404
        assert response.json()["type"] == "client_error"

    def test_query_count_does_not_depend_on_items_count(self, api_client: APIClient) -> None:
        one_item = id_by(api_client, ORDERS_URL, "number", "ORD-5")
        two_items = id_by(api_client, ORDERS_URL, "number", "ORD-1")

        assert queries_count(lambda: api_client.get(f"{ORDERS_URL}{one_item}/")) == queries_count(
            lambda: api_client.get(f"{ORDERS_URL}{two_items}/")
        )


# ============================================================================= products


class TestProducts:
    def test_lists_products_by_sku_with_category(self, api_client: APIClient) -> None:
        products = results(api_client, PRODUCTS_URL)

        assert [p["sku"] for p in products] == [
            "SKU-BOOK-1",
            "SKU-BOOK-2",
            "SKU-CABLE",
            "SKU-PHONE",
            "SKU-SHIRT",
        ]
        phone = products[3]
        assert phone == {
            "id": phone["id"],
            "sku": "SKU-PHONE",
            "name": "Смартфон X",
            "category": {"id": phone["category"]["id"], "name": "Электроника"},
        }

    def test_filters_by_category(self, api_client: APIClient) -> None:
        books_id = id_by(api_client, CATEGORIES_URL, "name", "Книги")

        skus = [p["sku"] for p in results(api_client, PRODUCTS_URL, category=books_id)]

        assert skus == ["SKU-BOOK-1", "SKU-BOOK-2"]

    @pytest.mark.parametrize(
        ("query", "expected"),
        [("КОД", ["SKU-BOOK-1", "SKU-BOOK-2"]), ("sku-phone", ["SKU-PHONE"])],
    )
    def test_searches_by_name_and_sku_case_insensitively(
        self, api_client: APIClient, query: str, expected: list[str]
    ) -> None:
        assert [p["sku"] for p in results(api_client, PRODUCTS_URL, search=query)] == expected

    def test_returns_single_product(self, api_client: APIClient) -> None:
        phone_id = id_by(api_client, PRODUCTS_URL, "sku", "SKU-PHONE")

        response = api_client.get(f"{PRODUCTS_URL}{phone_id}/")

        assert response.status_code == 200
        assert response.json()["name"] == "Смартфон X"

    def test_query_count_does_not_depend_on_page_size(self, api_client: APIClient) -> None:
        one = queries_count(lambda: api_client.get(PRODUCTS_URL, {"page_size": 1}))
        all_ = queries_count(lambda: api_client.get(PRODUCTS_URL, {"page_size": 5}))

        assert one == all_


# =========================================================================== categories


class TestCategories:
    def test_lists_categories_by_name_with_products_count(self, api_client: APIClient) -> None:
        categories = results(api_client, CATEGORIES_URL)

        assert [(c["name"], c["products_count"]) for c in categories] == [
            ("Книги", 2),
            ("Одежда", 1),
            ("Электроника", 2),
        ]

    def test_returns_single_category(self, api_client: APIClient) -> None:
        clothes_id = id_by(api_client, CATEGORIES_URL, "name", "Одежда")

        response = api_client.get(f"{CATEGORIES_URL}{clothes_id}/")

        assert response.status_code == 200
        assert response.json() == {"id": clothes_id, "name": "Одежда", "products_count": 1}


# ============================================================================ customers


class TestCustomers:
    def test_lists_customers_by_name_with_orders_count(self, api_client: APIClient) -> None:
        customers = results(api_client, CUSTOMERS_URL)

        assert [c["external_id"] for c in customers] == ["C-1", "C-2", "C-3"]
        anna = customers[0]
        assert anna == {
            "id": anna["id"],
            "external_id": "C-1",
            "name": "Анна Смирнова",
            "email": "anna@example.com",
            "city": "Москва",
            "orders_count": 2,
        }

    def test_filters_by_city(self, api_client: APIClient) -> None:
        moscow = results(api_client, CUSTOMERS_URL, city="Москва")

        assert [c["external_id"] for c in moscow] == ["C-1", "C-3"]

    @pytest.mark.parametrize(("query", "expected"), [("BORIS@", ["C-2"]), ("c-3", ["C-3"])])
    def test_searches_by_name_email_and_external_id(
        self, api_client: APIClient, query: str, expected: list[str]
    ) -> None:
        found = results(api_client, CUSTOMERS_URL, search=query)

        assert [c["external_id"] for c in found] == expected

    def test_unknown_customer_returns_404(self, api_client: APIClient) -> None:
        response = api_client.get(f"{CUSTOMERS_URL}999999/")

        assert response.status_code == 404
        assert response.json()["type"] == "client_error"

    def test_query_count_does_not_depend_on_page_size(self, api_client: APIClient) -> None:
        one = queries_count(lambda: api_client.get(CUSTOMERS_URL, {"page_size": 1}))
        all_ = queries_count(lambda: api_client.get(CUSTOMERS_URL, {"page_size": 3}))

        assert one == all_
