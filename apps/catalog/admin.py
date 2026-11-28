from django.contrib import admin

from apps.catalog.models import Category, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin[Category]):
    list_display = ("id", "name")
    search_fields = ("name",)
    ordering = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin[Product]):
    list_display = ("id", "sku", "name", "category")
    list_select_related = ("category",)
    list_filter = ("category",)
    search_fields = ("sku", "name")
    autocomplete_fields = ("category",)
    ordering = ("sku",)
