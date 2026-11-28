from rest_framework import serializers

from apps.catalog.api.serializers import ProductSerializer
from apps.customers.api.serializers import CustomerShortSerializer
from apps.orders.models import Order, OrderItem


class OrderItemSerializer(serializers.ModelSerializer[OrderItem]):
    product = ProductSerializer(read_only=True)
    total_price = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = OrderItem
        fields = ("id", "product", "quantity", "unit_price", "total_price")
        read_only_fields = fields


class OrderListSerializer(serializers.ModelSerializer[Order]):
    customer = CustomerShortSerializer(read_only=True)
    items_count = serializers.IntegerField(read_only=True, help_text="Число позиций в заказе.")
    # Без ограничения разрядов: каждая позиция ограничена numeric(14,2), а сумма многих
    # позиций — нет, и DecimalField(max_digits=…) ответил бы 500 на большом заказе.
    total_amount = serializers.DecimalField(
        max_digits=None, decimal_places=2, read_only=True, help_text="Сумма позиций заказа."
    )

    class Meta:
        model = Order
        fields: tuple[str, ...] = (
            "id",
            "number",
            "status",
            "ordered_at",
            "customer",
            "items_count",
            "total_amount",
        )
        read_only_fields: tuple[str, ...] = fields


class OrderDetailSerializer(OrderListSerializer):
    items = OrderItemSerializer(many=True, read_only=True)

    class Meta(OrderListSerializer.Meta):
        fields = (*OrderListSerializer.Meta.fields, "items")
        read_only_fields = fields
