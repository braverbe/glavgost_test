"""Запись чанка валидных строк через upsert-сервисы доменных приложений (ADR-0003)."""

from collections.abc import Sequence

from apps.catalog.services import ProductData, upsert_products
from apps.customers.services import CustomerData, upsert_customers
from apps.imports.schemas import OrderRow
from apps.orders.services import OrderData, OrderItemData, upsert_order_items, upsert_orders


def write_order_rows(rows: Sequence[OrderRow]) -> None:
    """Фиксированное число запросов на чанк: категории → товары → покупатели → заказы → позиции.

    Если атрибуты одной сущности расходятся между строками, побеждает последняя строка.
    Транзакцией управляет вызывающий код (политика ошибок).
    """
    if not rows:
        return
    product_ids = upsert_products(
        ProductData(sku=r.product_sku, name=r.product_name, category_name=r.category) for r in rows
    )
    customer_ids = upsert_customers(
        CustomerData(
            external_id=r.customer_id,
            name=r.customer_name,
            email=r.customer_email,
            city=r.customer_city,
        )
        for r in rows
    )
    order_ids = upsert_orders(
        OrderData(
            number=r.order_number,
            customer_id=customer_ids[r.customer_id],
            status=r.status,
            ordered_at=r.ordered_at,
        )
        for r in rows
    )
    upsert_order_items(
        OrderItemData(
            order_id=order_ids[r.order_number],
            product_id=product_ids[r.product_sku],
            quantity=r.quantity,
            unit_price=r.unit_price,
        )
        for r in rows
    )
