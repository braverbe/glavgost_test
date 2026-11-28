"""Фильтры списка заказов."""

from datetime import UTC, datetime

import pytest
from rest_framework.test import APIClient

from apps.customers.services import CustomerData, upsert_customers
from apps.orders.models import OrderStatus
from apps.orders.services import OrderData, upsert_orders

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize(
    ("number", "expected"),
    [("ORD-1", ["ORD-1"]), ("ORD", []), ("ord-1", []), ("ORD-404", [])],
)
def test_number_is_matched_exactly(api_client: APIClient, number: str, expected: list[str]) -> None:
    customer_id = upsert_customers([CustomerData("C-1", "Анна")])["C-1"]
    ordered_at = datetime(2026, 1, 10, tzinfo=UTC)
    upsert_orders(
        OrderData(order_number, customer_id, OrderStatus.NEW, ordered_at)
        for order_number in ("ORD-1", "ORD-10")
    )

    response = api_client.get("/api/v1/orders/", {"number": number})

    assert response.status_code == 200
    assert [order["number"] for order in response.json()["results"]] == expected
