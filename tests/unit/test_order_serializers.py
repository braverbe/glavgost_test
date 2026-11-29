"""Сериализация заказов: крупные суммы не должны приводить к 500."""

from datetime import UTC, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import cast

from apps.orders.api.serializers import OrderListSerializer
from apps.orders.models import Order


def test_large_order_total_is_serialized_without_overflow() -> None:
    """Замечание 6 ревью: сумма заказа ≥ 10¹⁴ ломала DecimalField(max_digits=16) → 500.

    Каждая позиция ограничена `numeric(14,2)`, но сумма заказа из многих позиций — нет.
    """
    order = SimpleNamespace(
        id=1,
        number="ORD-1",
        status="paid",
        ordered_at=datetime(2026, 1, 1, tzinfo=UTC),
        customer=SimpleNamespace(id=1, external_id="C-1", name="Анна"),
        items_count=150,
        total_amount=Decimal("123456789012345.67"),
    )

    data = OrderListSerializer(cast(Order, order)).data  # сериализатор только читает атрибуты

    assert data["total_amount"] == "123456789012345.67"
