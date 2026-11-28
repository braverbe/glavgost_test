"""Отчёты по продажам: каждый — один агрегирующий SQL-запрос (ADR-0007).

Бизнес-правила (docs/api.md#аналитика) собраны в `sold_items`: все отчёты строятся
от одного и того же набора позиций, поэтому определение выручки не расходится между ними.
"""

from dataclasses import dataclass
from datetime import UTC, date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Final

from django.db.models import Count, DateField, DecimalField, QuerySet, Sum, Value
from django.db.models.functions import Coalesce, TruncDay, TruncMonth, TruncWeek

from apps.common.dates import date_range_q
from apps.orders.models import OrderItem, OrderStatus

CENT: Final = Decimal("0.01")
ZERO_MONEY: Final = Decimal("0.00")
_MONEY: Final[DecimalField[Decimal, Decimal]] = DecimalField(max_digits=18, decimal_places=2)


class TopProductsMetric(StrEnum):
    REVENUE = "revenue"
    QUANTITY = "quantity"


class Granularity(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"


@dataclass(frozen=True, slots=True)
class SalesFilter:
    date_from: date | None = None
    date_to: date | None = None
    category_id: int | None = None


@dataclass(frozen=True, slots=True)
class SalesSummary:
    total_revenue: Decimal
    orders_count: int
    items_sold: int
    customers_count: int
    average_order_value: Decimal


@dataclass(frozen=True, slots=True)
class ProductSales:
    product_id: int
    sku: str
    name: str
    category_id: int
    category_name: str
    quantity_sold: int
    revenue: Decimal
    orders_count: int


@dataclass(frozen=True, slots=True)
class CategorySales:
    category_id: int
    category_name: str
    revenue: Decimal
    quantity_sold: int
    orders_count: int


@dataclass(frozen=True, slots=True)
class PeriodRevenue:
    period: date
    revenue: Decimal
    orders_count: int


def sold_items(filters: SalesFilter) -> QuerySet[OrderItem]:
    """Позиции, которые считаются продажами: без отменённых заказов, с фильтрами отчёта."""
    items = OrderItem.objects.exclude(order__status=OrderStatus.CANCELLED).filter(
        date_range_q("order__ordered_at", date_from=filters.date_from, date_to=filters.date_to)
    )
    if filters.category_id is not None:
        items = items.filter(product__category_id=filters.category_id)
    return items


def get_sales_summary(filters: SalesFilter) -> SalesSummary:
    totals = sold_items(filters).aggregate(
        total_revenue=Coalesce(Sum("total_price"), Value(ZERO_MONEY), output_field=_MONEY),
        orders_count=Count("order", distinct=True),
        items_sold=Coalesce(Sum("quantity"), 0),
        customers_count=Count("order__customer", distinct=True),
    )
    revenue: Decimal = totals["total_revenue"]
    orders_count: int = totals["orders_count"]
    return SalesSummary(
        total_revenue=revenue,
        orders_count=orders_count,
        items_sold=totals["items_sold"],
        customers_count=totals["customers_count"],
        average_order_value=_money(revenue / orders_count) if orders_count else ZERO_MONEY,
    )


_TOP_PRODUCTS_ORDERING: Final = {
    TopProductsMetric.REVENUE: "revenue",
    TopProductsMetric.QUANTITY: "quantity_sold",
}


def get_top_products(
    filters: SalesFilter, *, limit: int, order_by: TopProductsMetric
) -> list[ProductSales]:
    """Топ товаров по выбранной метрике; при равенстве — по sku (детерминированно)."""
    rows = (
        sold_items(filters)
        .values(
            "product_id",
            "product__sku",
            "product__name",
            "product__category_id",
            "product__category__name",
        )
        .annotate(
            quantity_sold=Sum("quantity"),
            revenue=Sum("total_price"),
            orders_count=Count("order", distinct=True),
        )
        .order_by(f"-{_TOP_PRODUCTS_ORDERING[order_by]}", "product__sku")[:limit]
    )
    return [
        ProductSales(
            product_id=row["product_id"],
            sku=row["product__sku"],
            name=row["product__name"],
            category_id=row["product__category_id"],
            category_name=row["product__category__name"],
            quantity_sold=row["quantity_sold"],
            revenue=row["revenue"],
            orders_count=row["orders_count"],
        )
        for row in rows
    ]


def get_sales_by_category(filters: SalesFilter) -> list[CategorySales]:
    """Отчёт по категориям с продажами; по убыванию выручки, при равенстве — по имени."""
    rows = (
        sold_items(filters)
        .values("product__category_id", "product__category__name")
        .annotate(
            revenue=Sum("total_price"),
            quantity_sold=Sum("quantity"),
            orders_count=Count("order", distinct=True),
        )
        .order_by("-revenue", "product__category__name")
    )
    return [
        CategorySales(
            category_id=row["product__category_id"],
            category_name=row["product__category__name"],
            revenue=row["revenue"],
            quantity_sold=row["quantity_sold"],
            orders_count=row["orders_count"],
        )
        for row in rows
    ]


_TRUNCATE: Final = {
    Granularity.DAY: TruncDay,
    Granularity.WEEK: TruncWeek,  # PostgreSQL: неделя начинается с понедельника
    Granularity.MONTH: TruncMonth,
}


def get_revenue_by_period(filters: SalesFilter, *, granularity: Granularity) -> list[PeriodRevenue]:
    """Выручка и число заказов по периодам (начало периода в UTC), по возрастанию."""
    period = _TRUNCATE[granularity]("order__ordered_at", output_field=DateField(), tzinfo=UTC)
    rows = (
        sold_items(filters)
        .annotate(period=period)
        .values("period")
        .annotate(revenue=Sum("total_price"), orders_count=Count("order", distinct=True))
        .order_by("period")
    )
    return [
        PeriodRevenue(
            period=row["period"], revenue=row["revenue"], orders_count=row["orders_count"]
        )
        for row in rows
    ]


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)
