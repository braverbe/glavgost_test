"""Сценарии чтения заказов."""

from decimal import Decimal

from django.db.models import Count, DecimalField, Exists, OuterRef, Prefetch, QuerySet, Sum, Value
from django.db.models.functions import Coalesce

from apps.orders.models import Order, OrderItem


def order_list() -> QuerySet[Order]:
    """Заказы с покупателем и итогами: `items_count`, `total_amount`.

    Агрегаты по позициям считаются в том же запросе; фильтры по связанным таблицам
    нужно накладывать через `Exists` (см. `filter_by_category`), иначе дополнительный
    JOIN размножит строки и исказит суммы.
    """
    return Order.objects.select_related("customer").annotate(
        items_count=Count("items"),
        total_amount=Coalesce(
            Sum("items__total_price"),
            Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=16, decimal_places=2),
        ),
    )


def order_detail() -> QuerySet[Order]:
    """`order_list` + позиции с товарами и категориями (2 запроса независимо от числа позиций)."""
    items = OrderItem.objects.select_related("product__category").order_by("pk")
    return order_list().prefetch_related(Prefetch("items", queryset=items))


def filter_by_category(orders: QuerySet[Order], category_id: int) -> QuerySet[Order]:
    """Заказы, где есть хотя бы один товар категории. Каждый заказ — один раз."""
    has_category_items = OrderItem.objects.filter(
        order=OuterRef("pk"), product__category_id=category_id
    )
    return orders.filter(Exists(has_category_items))
