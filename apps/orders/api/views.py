from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import serializers, viewsets

from apps.orders import selectors
from apps.orders.api.filters import OrderFilter
from apps.orders.api.serializers import OrderDetailSerializer, OrderListSerializer
from apps.orders.models import Order


@extend_schema_view(
    list=extend_schema(summary="Список заказов"),
    retrieve=extend_schema(summary="Заказ с позициями"),
)
@extend_schema(tags=["orders"])
class OrderViewSet(viewsets.ReadOnlyModelViewSet[Order]):
    filterset_class = OrderFilter
    ordering_fields = ("ordered_at", "total_amount", "number")
    ordering = ("-ordered_at",)

    def get_queryset(self) -> QuerySet[Order]:
        if self.action == "retrieve":
            return selectors.order_detail()
        return selectors.order_list()

    def get_serializer_class(self) -> type[serializers.BaseSerializer[Order]]:
        if self.action == "retrieve":
            return OrderDetailSerializer
        return OrderListSerializer
