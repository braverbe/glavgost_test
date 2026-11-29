"""Сценарии записи заказов."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from apps.common.upsert import bulk_upsert
from apps.orders.models import Order, OrderItem, OrderStatus


@dataclass(frozen=True, slots=True)
class OrderData:
    number: str
    customer_id: int
    status: OrderStatus
    ordered_at: datetime


@dataclass(frozen=True, slots=True)
class OrderItemData:
    order_id: int
    product_id: int
    quantity: int
    unit_price: Decimal


def upsert_orders(orders: Iterable[OrderData]) -> dict[str, int]:
    """Upsert заказов по `number`. Возвращает `{number: id}`."""
    saved = bulk_upsert(
        Order,
        (
            Order(
                number=o.number,
                customer_id=o.customer_id,
                status=o.status,
                ordered_at=o.ordered_at,
            )
            for o in orders
        ),
        unique_fields=["number"],
        update_fields=["customer", "status", "ordered_at"],
    )
    return {order.number: order.pk for order in saved}


def upsert_order_items(items: Iterable[OrderItemData]) -> None:
    """Upsert позиций по `(order, product)`: повтор позиции заменяет количество и цену."""
    bulk_upsert(
        OrderItem,
        (
            OrderItem(
                order_id=i.order_id,
                product_id=i.product_id,
                quantity=i.quantity,
                unit_price=i.unit_price,
            )
            for i in items
        ),
        unique_fields=["order", "product"],
        update_fields=["quantity", "unit_price"],
    )
