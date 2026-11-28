"""Общие фильтры API."""

from collections.abc import Sequence
from typing import Any

from django.db.models import QuerySet
from django_filters import rest_framework as filters
from rest_framework.filters import OrderingFilter
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.common.dates import date_range_q


class StableOrderingFilter(OrderingFilter):
    """`OrderingFilter`, который добавляет `pk` последним ключом сортировки.

    Без уникального ключа строки с равными значениями (одинаковая сумма, одна дата)
    могут менять порядок между запросами, и пагинация «теряет» или дублирует записи.
    """

    def get_ordering(
        self, request: Request, queryset: QuerySet[Any], view: APIView
    ) -> Sequence[str] | None:
        ordering = super().get_ordering(request, queryset, view)
        if not ordering:
            return ordering
        stable = list(ordering)
        if not any(field.lstrip("-") in {"pk", "id"} for field in stable):
            stable.append("-pk" if stable[0].startswith("-") else "pk")
        return stable


class DateRangeFilterSet(filters.FilterSet):
    """Фильтры `date_from` / `date_to` (включительно) по datetime-полю `date_range_field`."""

    date_range_field: str = ""

    date_from = filters.DateFilter(method="filter_date_from", label="Дата с (включительно)")
    date_to = filters.DateFilter(method="filter_date_to", label="Дата по (включительно)")

    def filter_date_from(self, queryset: QuerySet[Any], name: str, value: Any) -> QuerySet[Any]:
        return queryset.filter(date_range_q(self.date_range_field, date_from=value, date_to=None))

    def filter_date_to(self, queryset: QuerySet[Any], name: str, value: Any) -> QuerySet[Any]:
        return queryset.filter(date_range_q(self.date_range_field, date_from=None, date_to=value))
