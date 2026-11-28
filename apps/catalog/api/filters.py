from django_filters import rest_framework as filters

from apps.catalog.models import Category, Product


class ProductFilter(filters.FilterSet):
    category = filters.ModelChoiceFilter(queryset=Category.objects.all(), label="ID категории")

    class Meta:
        model = Product
        fields = ("category",)
