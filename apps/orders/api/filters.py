from django.db.models import QuerySet
from django_filters import rest_framework as filters

from apps.catalog.models import Category
from apps.common.filters import DateRangeFilterSet, DateRangeForm
from apps.customers.models import Customer
from apps.orders import selectors
from apps.orders.models import Order, OrderStatus


class OrderFilter(DateRangeFilterSet):
    date_range_field = "ordered_at"

    status = filters.ChoiceFilter(choices=OrderStatus.choices)
    customer = filters.ModelChoiceFilter(queryset=Customer.objects.all(), label="ID покупателя")
    category = filters.ModelChoiceFilter(
        queryset=Category.objects.all(),
        method="filter_category",
        label="ID категории: заказы, где есть товары категории",
    )

    class Meta:
        model = Order
        fields = ("status", "customer", "category", "date_from", "date_to")
        form = DateRangeForm

    def filter_category(
        self, queryset: QuerySet[Order], name: str, value: Category
    ) -> QuerySet[Order]:
        return selectors.filter_by_category(queryset, value.pk)
