from datetime import UTC, datetime
from typing import Final

from django.db import models
from django.db.models import F, Q

from apps.catalog.models import Product
from apps.common.money import DECIMAL_PLACES
from apps.customers.models import Customer

#: Допустимые даты заказа — полуинтервал [MIN, MAX). `timestamptz` хранит и годы, которых нет
#: в `datetime` (до н. э., после 9999): такую строку можно записать, но нельзя прочитать.
ORDERED_AT_MIN: Final = datetime(2000, 1, 1, tzinfo=UTC)
ORDERED_AT_MAX: Final = datetime(2100, 1, 1, tzinfo=UTC)


class OrderStatus(models.TextChoices):
    NEW = "new", "Новый"
    PAID = "paid", "Оплачен"
    SHIPPED = "shipped", "Отправлен"
    DELIVERED = "delivered", "Доставлен"
    CANCELLED = "cancelled", "Отменён"


class Order(models.Model):
    """Заказ. Естественный ключ — `number`."""

    number = models.CharField("номер", max_length=64, unique=True)
    customer = models.ForeignKey(
        Customer, verbose_name="покупатель", on_delete=models.PROTECT, related_name="orders"
    )
    status = models.CharField("статус", max_length=16, choices=OrderStatus.choices)
    ordered_at = models.DateTimeField("дата заказа", db_index=True)

    class Meta:
        verbose_name = "заказ"
        verbose_name_plural = "заказы"
        constraints = (
            models.CheckConstraint(condition=~Q(number=""), name="orders_order_number_not_empty"),
            models.CheckConstraint(
                condition=Q(status__in=OrderStatus.values), name="orders_order_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(ordered_at__gte=ORDERED_AT_MIN, ordered_at__lt=ORDERED_AT_MAX),
                name="orders_order_ordered_at_in_range",
            ),
        )

    def __str__(self) -> str:
        return self.number


class OrderItem(models.Model):
    """Позиция заказа: товар, количество и цена **на момент заказа**."""

    # Без отдельного индекса: его роль выполняет UNIQUE(order, product) — order в нём первый.
    order = models.ForeignKey(
        Order,
        verbose_name="заказ",
        on_delete=models.CASCADE,
        related_name="items",
        db_index=False,
    )
    product = models.ForeignKey(
        Product, verbose_name="товар", on_delete=models.PROTECT, related_name="order_items"
    )
    quantity = models.PositiveIntegerField("количество")
    unit_price = models.DecimalField(
        "цена за единицу", max_digits=12, decimal_places=DECIMAL_PLACES
    )
    # Считается самой БД: не может разойтись с quantity/unit_price, агрегаты суммируют готовое.
    total_price = models.GeneratedField(
        verbose_name="сумма",
        expression=F("quantity") * F("unit_price"),
        output_field=models.DecimalField(max_digits=14, decimal_places=DECIMAL_PLACES),
        db_persist=True,
    )

    class Meta:
        verbose_name = "позиция заказа"
        verbose_name_plural = "позиции заказа"
        constraints = (
            models.UniqueConstraint(
                fields=["order", "product"], name="orders_orderitem_unique_product_per_order"
            ),
            models.CheckConstraint(
                condition=Q(quantity__gt=0), name="orders_orderitem_quantity_positive"
            ),
            models.CheckConstraint(
                condition=Q(unit_price__gte=0), name="orders_orderitem_unit_price_non_negative"
            ),
        )

    def __str__(self) -> str:
        return f"{self.order_id}: {self.product_id} × {self.quantity}"
