from rest_framework import serializers

from apps.catalog.models import Category, Product


class CategoryShortSerializer(serializers.ModelSerializer[Category]):
    class Meta:
        model = Category
        fields = ("id", "name")
        read_only_fields = fields


class CategorySerializer(serializers.ModelSerializer[Category]):
    products_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Category
        fields = ("id", "name", "products_count")
        read_only_fields = fields


class ProductSerializer(serializers.ModelSerializer[Product]):
    category = CategoryShortSerializer(read_only=True)

    class Meta:
        model = Product
        fields = ("id", "sku", "name", "category")
        read_only_fields = fields
