from django_filters import rest_framework as filters

from apps.customers.models import Customer


class CustomerFilter(filters.FilterSet):
    class Meta:
        model = Customer
        fields = ("city",)
