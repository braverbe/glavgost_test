"""Детали отчётов, которые сложно увидеть через приёмочные тесты."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from django.db.models import Q

from apps.analytics.selectors import SalesFilter, get_sales_summary
from apps.catalog.services import ProductData, upsert_products
from apps.common.dates import date_range_q
from apps.customers.services import CustomerData, upsert_customers
from apps.orders.models import Order, OrderStatus
from apps.orders.services import OrderData, OrderItemData, upsert_order_items, upsert_orders


def create_order(number: str, ordered_at: datetime, unit_price: str) -> None:
    product_ids = upsert_products([ProductData("SKU-1", "Товар", "Категория")])
    customer_ids = upsert_customers([CustomerData("C-1", "Анна")])
    order_ids = upsert_orders(
        [OrderData(number, customer_ids["C-1"], OrderStatus.PAID, ordered_at)]
    )
    upsert_order_items(
        [OrderItemData(order_ids[number], product_ids["SKU-1"], 1, Decimal(unit_price))]
    )


@pytest.mark.django_db
def test_average_order_value_rounds_half_up() -> None:
    """0.25 / 2 = 0.125: «банковское» округление дало бы 0.12, коммерческое — 0.13."""
    create_order("ORD-1", datetime(2026, 1, 1, tzinfo=UTC), "0.20")
    create_order("ORD-2", datetime(2026, 1, 2, tzinfo=UTC), "0.05")

    summary = get_sales_summary(SalesFilter())

    assert summary.total_revenue == Decimal("0.25")
    assert summary.average_order_value == Decimal("0.13")


@pytest.mark.django_db
def test_date_range_includes_last_microsecond_of_date_to() -> None:
    create_order("ORD-LATE", datetime(2026, 1, 15, 23, 59, 59, 999999, tzinfo=UTC), "1.00")
    create_order("ORD-NEXT", datetime(2026, 1, 16, tzinfo=UTC), "1.00")

    in_range = Order.objects.filter(
        date_range_q("ordered_at", date_from=date(2026, 1, 15), date_to=date(2026, 1, 15))
    )

    assert list(in_range.values_list("number", flat=True)) == ["ORD-LATE"]


def test_date_range_without_bounds_matches_everything() -> None:
    assert date_range_q("ordered_at", date_from=None, date_to=None) == Q()
