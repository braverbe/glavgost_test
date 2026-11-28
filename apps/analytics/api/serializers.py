from typing import Any

from rest_framework import serializers

from apps.analytics.selectors import Granularity, SalesFilter, TopProductsMetric
from apps.catalog.models import Category


def _money_field(help_text: str) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=None, decimal_places=2, help_text=help_text)


# ------------------------------------------------------------------- query parameters


class SalesFilterParamsSerializer(serializers.Serializer[SalesFilter]):
    """Общие фильтры всех отчётов."""

    date_from = serializers.DateField(required=False, help_text="Дата заказа с (включительно).")
    date_to = serializers.DateField(required=False, help_text="Дата заказа по (включительно).")
    category = serializers.PrimaryKeyRelatedField(
        queryset=Category.objects.all(),
        required=False,
        help_text="ID категории: метрики считаются только по её позициям.",
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        date_from, date_to = attrs.get("date_from"), attrs.get("date_to")
        if date_from and date_to and date_from > date_to:
            raise serializers.ValidationError("date_from не может быть позже date_to.")
        return attrs

    def to_filter(self) -> SalesFilter:
        data = self.validated_data
        category: Category | None = data.get("category")
        return SalesFilter(
            date_from=data.get("date_from"),
            date_to=data.get("date_to"),
            category_id=category.pk if category else None,
        )


class TopProductsParamsSerializer(SalesFilterParamsSerializer):
    limit = serializers.IntegerField(min_value=1, max_value=100, default=10)
    order_by = serializers.ChoiceField(
        choices=[metric.value for metric in TopProductsMetric],
        default=TopProductsMetric.REVENUE.value,
    )


class RevenueByPeriodParamsSerializer(SalesFilterParamsSerializer):
    granularity = serializers.ChoiceField(
        choices=[granularity.value for granularity in Granularity],
        default=Granularity.MONTH.value,
    )


# ---------------------------------------------------------------------------- responses


class SalesSummarySerializer(serializers.Serializer[Any]):
    total_revenue = _money_field("Выручка без отменённых заказов.")
    orders_count = serializers.IntegerField()
    items_sold = serializers.IntegerField(help_text="Сумма количества по позициям.")
    customers_count = serializers.IntegerField(help_text="Уникальные покупатели.")
    average_order_value = _money_field("Средний чек: выручка / число заказов.")


class ProductSalesSerializer(serializers.Serializer[Any]):
    product_id = serializers.IntegerField()
    sku = serializers.CharField()
    name = serializers.CharField()
    category_id = serializers.IntegerField()
    category_name = serializers.CharField()
    quantity_sold = serializers.IntegerField()
    revenue = _money_field("Выручка по товару.")
    orders_count = serializers.IntegerField()


class CategorySalesSerializer(serializers.Serializer[Any]):
    category_id = serializers.IntegerField()
    category_name = serializers.CharField()
    revenue = _money_field("Выручка по категории.")
    quantity_sold = serializers.IntegerField()
    orders_count = serializers.IntegerField()


class PeriodRevenueSerializer(serializers.Serializer[Any]):
    period = serializers.DateField(help_text="Начало периода (UTC).")
    revenue = _money_field("Выручка за период.")
    orders_count = serializers.IntegerField()


class TopProductsReportSerializer(serializers.Serializer[Any]):
    results = ProductSalesSerializer(many=True)


class CategoriesReportSerializer(serializers.Serializer[Any]):
    results = CategorySalesSerializer(many=True)


class RevenueByPeriodReportSerializer(serializers.Serializer[Any]):
    results = PeriodRevenueSerializer(many=True)
