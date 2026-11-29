from rest_framework import serializers

from apps.customers.models import Customer


class CustomerShortSerializer(serializers.ModelSerializer[Customer]):
    class Meta:
        model = Customer
        fields = ("id", "external_id", "name")
        read_only_fields = fields


class CustomerSerializer(serializers.ModelSerializer[Customer]):
    orders_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Customer
        fields = ("id", "external_id", "name", "email", "city", "orders_count")
        read_only_fields = fields
