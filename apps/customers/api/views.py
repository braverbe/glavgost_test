from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import viewsets

from apps.customers import selectors
from apps.customers.api.filters import CustomerFilter
from apps.customers.api.serializers import CustomerSerializer
from apps.customers.models import Customer


@extend_schema_view(
    list=extend_schema(summary="Список покупателей"),
    retrieve=extend_schema(summary="Покупатель"),
)
@extend_schema(tags=["customers"])
class CustomerViewSet(viewsets.ReadOnlyModelViewSet[Customer]):
    serializer_class = CustomerSerializer
    filterset_class = CustomerFilter
    search_fields = ("name", "email", "external_id")
    ordering_fields = ("name", "orders_count")
    ordering = ("name",)

    def get_queryset(self) -> QuerySet[Customer]:
        return selectors.customer_list()
