from django.db import models
from django.db.models import Q


class Category(models.Model):
    """Категория товаров. Естественный ключ — `name`."""

    name = models.CharField("название", max_length=255, unique=True)

    class Meta:
        verbose_name = "категория"
        verbose_name_plural = "категории"
        constraints = (
            models.CheckConstraint(condition=~Q(name=""), name="catalog_category_name_not_empty"),
        )

    def __str__(self) -> str:
        return self.name


class Product(models.Model):
    """Товар. Естественный ключ — `sku`.

    Цены здесь нет намеренно: цена — свойство продажи (`orders.OrderItem.unit_price`).
    """

    sku = models.CharField("артикул", max_length=64, unique=True)
    name = models.CharField("название", max_length=255)
    category = models.ForeignKey(
        Category,
        verbose_name="категория",
        on_delete=models.PROTECT,
        related_name="products",
    )

    class Meta:
        verbose_name = "товар"
        verbose_name_plural = "товары"
        constraints = (
            models.CheckConstraint(condition=~Q(sku=""), name="catalog_product_sku_not_empty"),
        )

    def __str__(self) -> str:
        return f"{self.sku} — {self.name}"
