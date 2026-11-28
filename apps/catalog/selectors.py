"""Сценарии чтения каталога."""

from django.db.models import Count, QuerySet

from apps.catalog.models import Category, Product


def product_list() -> QuerySet[Product]:
    return Product.objects.select_related("category")


def category_list() -> QuerySet[Category]:
    return Category.objects.annotate(products_count=Count("products"))
