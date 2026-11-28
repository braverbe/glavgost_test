"""Сводная аналитика: summary, топ товаров, отчёт по категориям, выручка по периодам.

Контракт и бизнес-правила: docs/api.md#аналитика. Ожидаемые числа — tests/acceptance/dataset.py.
"""

from decimal import Decimal
from typing import Any

import pytest
from rest_framework.test import APIClient

from tests.acceptance import dataset
from tests.acceptance.client import API, error_attrs, id_by

pytestmark = [pytest.mark.acceptance, pytest.mark.django_db(transaction=True)]

SUMMARY_URL = f"{API}/analytics/summary/"
TOP_PRODUCTS_URL = f"{API}/analytics/top-products/"
CATEGORIES_REPORT_URL = f"{API}/analytics/categories/"
REVENUE_BY_PERIOD_URL = f"{API}/analytics/revenue-by-period/"
ALL_REPORTS = (SUMMARY_URL, TOP_PRODUCTS_URL, CATEGORIES_REPORT_URL, REVENUE_BY_PERIOD_URL)


def get(api_client: APIClient, url: str, **params: Any) -> Any:
    response = api_client.get(url, params)
    assert response.status_code == 200, response.content
    return response.json()


def category_id(api_client: APIClient, name: str) -> int:
    return id_by(api_client, f"{API}/categories/", "name", name)


def pick(items: list[dict[str, Any]], *keys: str) -> list[dict[str, Any]]:
    return [{key: item[key] for key in keys} for item in items]


# ============================================================================== summary


@pytest.mark.usefixtures("imported_dataset")
class TestSummary:
    def test_excludes_cancelled_orders(self, api_client: APIClient) -> None:
        assert get(api_client, SUMMARY_URL) == dataset.SUMMARY

    def test_filters_by_date_from(self, api_client: APIClient) -> None:
        assert get(api_client, SUMMARY_URL, date_from="2026-02-01") == {
            "total_revenue": "4650.00",
            "orders_count": 2,
            "items_sold": 4,
            "customers_count": 1,
            "average_order_value": "2325.00",
        }

    def test_date_to_includes_whole_day(self, api_client: APIClient) -> None:
        assert get(api_client, SUMMARY_URL, date_to="2026-01-15") == {
            "total_revenue": "54500.00",
            "orders_count": 2,
            "items_sold": 5,
            "customers_count": 2,
            "average_order_value": "27250.00",
        }

    def test_rounds_average_to_kopecks(self, api_client: APIClient) -> None:
        january = get(api_client, SUMMARY_URL, date_from="2026-01-01", date_to="2026-01-31")

        assert january["total_revenue"] == "58400.00"
        assert january["average_order_value"] == "19466.67"  # 58400 / 3

    def test_category_filter_counts_only_items_of_category(self, api_client: APIClient) -> None:
        books = get(api_client, SUMMARY_URL, category=category_id(api_client, "Книги"))

        assert books == {
            "total_revenue": "6500.00",
            "orders_count": 2,
            "items_sold": 4,
            "customers_count": 2,
            "average_order_value": "3250.00",
        }

    def test_combines_filters(self, api_client: APIClient) -> None:
        clothes_in_february = get(
            api_client,
            SUMMARY_URL,
            category=category_id(api_client, "Одежда"),
            date_from="2026-02-01",
        )

        assert clothes_in_february["total_revenue"] == "1200.00"
        assert clothes_in_february["orders_count"] == 1


# ========================================================================= top products


@pytest.mark.usefixtures("imported_dataset")
class TestTopProducts:
    def test_orders_by_revenue_by_default(self, api_client: APIClient) -> None:
        top = get(api_client, TOP_PRODUCTS_URL)["results"]

        assert pick(top, "sku", "revenue", "quantity_sold", "orders_count") == (
            dataset.TOP_BY_REVENUE
        )
        phone = top[0]
        assert phone == {
            "product_id": phone["product_id"],
            "sku": "SKU-PHONE",
            "name": "Смартфон X",
            "category_id": category_id(api_client, "Электроника"),
            "category_name": "Электроника",
            "quantity_sold": 1,
            "revenue": "50000.00",
            "orders_count": 1,
        }

    def test_orders_by_quantity_with_sku_as_tiebreaker(self, api_client: APIClient) -> None:
        top = get(api_client, TOP_PRODUCTS_URL, order_by="quantity")["results"]

        assert [item["sku"] for item in top] == dataset.TOP_BY_QUANTITY_SKUS

    def test_respects_limit(self, api_client: APIClient) -> None:
        top = get(api_client, TOP_PRODUCTS_URL, limit=2)["results"]

        assert [item["sku"] for item in top] == ["SKU-PHONE", "SKU-BOOK-1"]

    def test_filters_by_category(self, api_client: APIClient) -> None:
        electronics = category_id(api_client, "Электроника")

        top = get(api_client, TOP_PRODUCTS_URL, category=electronics)["results"]

        assert [item["sku"] for item in top] == ["SKU-PHONE", "SKU-CABLE"]


# ===================================================================== categories report


@pytest.mark.usefixtures("imported_dataset")
class TestCategoriesReport:
    def test_reports_each_category_ordered_by_revenue(self, api_client: APIClient) -> None:
        report = get(api_client, CATEGORIES_REPORT_URL)["results"]

        assert pick(report, "category_name", "revenue", "quantity_sold", "orders_count") == (
            dataset.CATEGORIES_REPORT
        )
        assert report[0]["category_id"] == category_id(api_client, "Электроника")

    def test_category_revenues_add_up_to_total(self, api_client: APIClient) -> None:
        report = get(api_client, CATEGORIES_REPORT_URL)["results"]

        total = sum(Decimal(item["revenue"]) for item in report)
        assert total == Decimal(str(dataset.SUMMARY["total_revenue"]))

    def test_includes_only_categories_with_sales_in_period(self, api_client: APIClient) -> None:
        # 2026-02-10 — только отменённый ORD-5: продаж нет
        report = get(
            api_client, CATEGORIES_REPORT_URL, date_from="2026-02-10", date_to="2026-02-10"
        )

        assert report["results"] == []


# ===================================================================== revenue by period


@pytest.mark.usefixtures("imported_dataset")
class TestRevenueByPeriod:
    def test_groups_by_month_by_default(self, api_client: APIClient) -> None:
        assert get(api_client, REVENUE_BY_PERIOD_URL)["results"] == dataset.REVENUE_BY_MONTH

    @pytest.mark.parametrize(
        ("granularity", "expected"),
        [
            ("day", dataset.REVENUE_BY_DAY),
            ("week", dataset.REVENUE_BY_WEEK),
            ("month", dataset.REVENUE_BY_MONTH),
        ],
    )
    def test_groups_by_granularity(
        self, api_client: APIClient, granularity: str, expected: list[dict[str, Any]]
    ) -> None:
        response = get(api_client, REVENUE_BY_PERIOD_URL, granularity=granularity)

        assert response["results"] == expected

    def test_filters_by_category(self, api_client: APIClient) -> None:
        books = category_id(api_client, "Книги")

        assert get(api_client, REVENUE_BY_PERIOD_URL, category=books)["results"] == [
            {"period": "2026-01-01", "revenue": "3500.00", "orders_count": 1},
            {"period": "2026-02-01", "revenue": "3000.00", "orders_count": 1},
        ]


# ============================================================================ edge cases


class TestEmptyData:
    def test_summary_returns_zeros(self, api_client: APIClient) -> None:
        assert get(api_client, SUMMARY_URL) == {
            "total_revenue": "0.00",
            "orders_count": 0,
            "items_sold": 0,
            "customers_count": 0,
            "average_order_value": "0.00",
        }

    @pytest.mark.parametrize(
        "url", [TOP_PRODUCTS_URL, CATEGORIES_REPORT_URL, REVENUE_BY_PERIOD_URL]
    )
    def test_reports_return_empty_results(self, api_client: APIClient, url: str) -> None:
        assert get(api_client, url) == {"results": []}


class TestParameterValidation:
    @pytest.mark.parametrize(
        ("url", "params", "attr"),
        [
            (TOP_PRODUCTS_URL, {"limit": 0}, "limit"),
            (TOP_PRODUCTS_URL, {"limit": 101}, "limit"),
            (TOP_PRODUCTS_URL, {"limit": "many"}, "limit"),
            (TOP_PRODUCTS_URL, {"order_by": "price"}, "order_by"),
            (REVENUE_BY_PERIOD_URL, {"granularity": "year"}, "granularity"),
            (SUMMARY_URL, {"date_from": "15.01.2026"}, "date_from"),
            (SUMMARY_URL, {"category": 999_999}, "category"),
        ],
    )
    def test_rejects_invalid_parameter(
        self, api_client: APIClient, url: str, params: dict[str, Any], attr: str
    ) -> None:
        response = api_client.get(url, params)

        assert response.status_code == 400
        assert error_attrs(response) == [attr]

    @pytest.mark.parametrize("url", ALL_REPORTS)
    def test_rejects_inverted_date_range(self, api_client: APIClient, url: str) -> None:
        response = api_client.get(url, {"date_from": "2026-02-01", "date_to": "2026-01-01"})

        assert response.status_code == 400
        assert response.json()["type"] == "validation_error"

    def test_accepts_boundary_limits(self, api_client: APIClient) -> None:
        assert api_client.get(TOP_PRODUCTS_URL, {"limit": 1}).status_code == 200
        assert api_client.get(TOP_PRODUCTS_URL, {"limit": 100}).status_code == 200
