"""Сценарии чтения покупателей."""

from django.db.models import Count, QuerySet

from apps.customers.models import Customer


def customer_list() -> QuerySet[Customer]:
    return Customer.objects.annotate(orders_count=Count("orders"))
