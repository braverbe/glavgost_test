from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import viewsets

from apps.catalog import selectors
from apps.catalog.api.filters import ProductFilter
from apps.catalog.api.serializers import CategorySerializer, ProductSerializer
from apps.catalog.models import Category, Product


@extend_schema_view(
    list=extend_schema(summary="Список товаров"),
    retrieve=extend_schema(summary="Товар"),
)
@extend_schema(tags=["catalog"])
class ProductViewSet(viewsets.ReadOnlyModelViewSet[Product]):
    serializer_class = ProductSerializer
    filterset_class = ProductFilter
    search_fields = ("sku", "name")
    ordering_fields = ("sku", "name")
    ordering = ("sku",)

    def get_queryset(self) -> QuerySet[Product]:
        return selectors.product_list()


@extend_schema_view(
    list=extend_schema(summary="Список категорий"),
    retrieve=extend_schema(summary="Категория"),
)
@extend_schema(tags=["catalog"])
class CategoryViewSet(viewsets.ReadOnlyModelViewSet[Category]):
    serializer_class = CategorySerializer
    ordering_fields = ("name", "products_count")
    ordering = ("name",)

    def get_queryset(self) -> QuerySet[Category]:
        return selectors.category_list()
