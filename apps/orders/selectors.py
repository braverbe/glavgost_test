"""Сценарии чтения заказов."""

from decimal import Decimal
from typing import Final

from django.db.models import (
    Count,
    DecimalField,
    Exists,
    IntegerField,
    OuterRef,
    Prefetch,
    QuerySet,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce

from apps.orders.models import Order, OrderItem

# Тип результата подзапроса; разрядность суммы заказа не ограничиваем (см. сериализатор).
_MONEY: Final[DecimalField[Decimal, Decimal]] = DecimalField(max_digits=None, decimal_places=2)


def order_list() -> QuerySet[Order]:
    """Заказы с покупателем и итогами: `items_count`, `total_amount`.

    Итоги — коррелированные подзапросы, а не `JOIN … GROUP BY`: PostgreSQL вычисляет их
    только для строк страницы. При сортировке по дате (по умолчанию) план — обход индекса
    `ordered_at` с `LIMIT`, и время ответа не зависит от числа заказов в базе. По той же
    причине фильтры по связанным таблицам не размножают строки (см. `filter_by_category`).
    """
    items = OrderItem.objects.filter(order=OuterRef("pk")).order_by().values("order")
    return Order.objects.select_related("customer").annotate(
        items_count=Coalesce(
            Subquery(
                items.annotate(count=Count("pk")).values("count"), output_field=IntegerField()
            ),
            0,
        ),
        total_amount=Coalesce(
            Subquery(items.annotate(total=Sum("total_price")).values("total"), output_field=_MONEY),
            Value(Decimal("0.00")),
            output_field=_MONEY,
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
