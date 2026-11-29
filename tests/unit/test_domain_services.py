"""Upsert-сервисы доменных приложений и инварианты моделей на уровне БД."""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from apps.catalog.models import Category, Product
from apps.catalog.services import ProductData, upsert_categories, upsert_products
from apps.customers.models import Customer
from apps.customers.services import CustomerData, upsert_customers
from apps.orders.models import Order, OrderItem, OrderStatus
from apps.orders.services import OrderData, OrderItemData, upsert_order_items, upsert_orders

pytestmark = pytest.mark.django_db

ORDERED_AT = datetime(2026, 1, 10, 10, 0, tzinfo=UTC)


def make_order(number: str = "ORD-1") -> tuple[int, int]:
    """Создаёт заказ с одним товаром; возвращает (order_id, product_id)."""
    product_ids = upsert_products([ProductData("SKU-1", "Товар", "Категория")])
    customer_ids = upsert_customers([CustomerData("C-1", "Анна")])
    order_ids = upsert_orders([OrderData(number, customer_ids["C-1"], OrderStatus.NEW, ORDERED_AT)])
    return order_ids[number], product_ids["SKU-1"]


class TestUpsertCategories:
    def test_returns_ids_for_new_and_existing(self) -> None:
        existing = Category.objects.create(name="Книги")

        ids = upsert_categories(["Книги", "Одежда"])

        assert ids["Книги"] == existing.pk
        assert set(ids) == {"Книги", "Одежда"}
        assert Category.objects.count() == 2

    def test_empty_input_does_nothing(self) -> None:
        assert upsert_categories([]) == {}


class TestUpsertProducts:
    def test_creates_products_with_categories(self) -> None:
        ids = upsert_products([ProductData("SKU-1", "Кабель", "Электроника")])

        product = Product.objects.select_related("category").get(pk=ids["SKU-1"])
        assert product.name == "Кабель"
        assert product.category.name == "Электроника"

    def test_updates_existing_product_and_last_duplicate_wins(self) -> None:
        upsert_products([ProductData("SKU-1", "Старое", "Электроника")])

        upsert_products(
            [
                ProductData("SKU-1", "Промежуточное", "Электроника"),
                ProductData("SKU-1", "Новое", "Аксессуары"),
            ]
        )

        product = Product.objects.select_related("category").get(sku="SKU-1")
        assert (product.name, product.category.name) == ("Новое", "Аксессуары")
        assert Product.objects.count() == 1


class TestUpsertCustomers:
    """Пустые email и город не затирают сохранённые значения (ADR-0003, docs/import.md)."""

    def test_updates_name_and_filled_optional_fields(self) -> None:
        upsert_customers([CustomerData("C-1", "Анна", "a@example.com", "Москва")])

        ids = upsert_customers([CustomerData("C-1", "Анна С.", "anna@example.com", "Казань")])

        customer = Customer.objects.get(pk=ids["C-1"])
        assert (customer.name, customer.email, customer.city) == (
            "Анна С.",
            "anna@example.com",
            "Казань",
        )

    @pytest.mark.parametrize(
        ("email", "city", "expected"),
        [
            ("", "", ("a@example.com", "Москва")),
            ("", "Казань", ("a@example.com", "Казань")),
            ("new@example.com", "", ("new@example.com", "Москва")),
        ],
    )
    def test_empty_optional_fields_keep_stored_values(
        self, email: str, city: str, expected: tuple[str, str]
    ) -> None:
        upsert_customers([CustomerData("C-1", "Анна", "a@example.com", "Москва")])

        upsert_customers([CustomerData("C-1", "Анна С.", email, city)])

        customer = Customer.objects.get()
        assert customer.name == "Анна С."
        assert (customer.email, customer.city) == expected

    def test_last_non_empty_value_wins_within_one_batch(self) -> None:
        upsert_customers(
            [
                CustomerData("C-1", "Анна", "first@example.com", "Москва"),
                CustomerData("C-1", "Анна", "second@example.com", ""),
                CustomerData("C-1", "Анна С.", "", ""),
            ]
        )

        customer = Customer.objects.get()
        assert (customer.name, customer.email, customer.city) == (
            "Анна С.",
            "second@example.com",
            "Москва",
        )

    def test_new_customer_without_optional_fields_is_created(self) -> None:
        ids = upsert_customers(
            [CustomerData("C-1", "Анна"), CustomerData("C-2", "Борис", city="Казань")]
        )

        assert set(ids) == {"C-1", "C-2"}
        assert Customer.objects.get(external_id="C-1").email == ""
        assert Customer.objects.get(external_id="C-2").city == "Казань"

    def test_uses_fixed_number_of_queries(self, django_assert_max_num_queries: Any) -> None:
        upsert_customers([CustomerData(f"C-{n}", "X", "x@example.com", "Москва") for n in range(5)])
        batch = [
            CustomerData(f"C-{n}", "Y", *[("", ""), ("e@example.com", ""), ("", "Казань"),
                                          ("e@example.com", "Казань")][n % 4])
            for n in range(40)
        ]  # fmt: skip

        with django_assert_max_num_queries(4):
            upsert_customers(batch)


class TestUpsertOrders:
    def test_reimport_updates_order_and_keeps_single_item_per_product(self) -> None:
        order_id, product_id = make_order()
        upsert_order_items([OrderItemData(order_id, product_id, 2, Decimal("500.00"))])

        upsert_order_items(
            [
                OrderItemData(order_id, product_id, 3, Decimal("450.00")),
                OrderItemData(order_id, product_id, 5, Decimal("400.00")),
            ]
        )

        item = OrderItem.objects.get()
        assert (item.quantity, item.unit_price) == (5, Decimal("400.00"))

    def test_total_price_is_computed_by_database(self) -> None:
        order_id, product_id = make_order()

        upsert_order_items([OrderItemData(order_id, product_id, 3, Decimal("33.35"))])

        assert OrderItem.objects.get().total_price == Decimal("100.05")

    def test_returns_ids_of_updated_orders(self) -> None:
        order_id, _ = make_order()
        customer_id = Customer.objects.get().pk

        ids = upsert_orders([OrderData("ORD-1", customer_id, OrderStatus.PAID, ORDERED_AT)])

        assert ids == {"ORD-1": order_id}
        assert Order.objects.get().status == OrderStatus.PAID


class TestDatabaseConstraints:
    @pytest.mark.parametrize(
        ("quantity", "unit_price"),
        [(0, Decimal("1.00")), (1, Decimal("-0.01"))],
    )
    def test_rejects_invalid_item_values(self, quantity: int, unit_price: Decimal) -> None:
        order_id, product_id = make_order()

        with pytest.raises(IntegrityError), transaction.atomic():
            OrderItem.objects.create(
                order_id=order_id, product_id=product_id, quantity=quantity, unit_price=unit_price
            )

    def test_rejects_unknown_status(self) -> None:
        customer = Customer.objects.create(external_id="C-1", name="Анна")

        with pytest.raises(IntegrityError), transaction.atomic():
            Order.objects.create(
                number="ORD-1", customer=customer, status="lost", ordered_at=ORDERED_AT
            )

    @pytest.mark.parametrize(
        "ordered_at",
        [datetime(1999, 12, 31, 23, 59, 59, tzinfo=UTC), datetime(2100, 1, 1, tzinfo=UTC)],
    )
    def test_rejects_ordered_at_out_of_range(self, ordered_at: datetime) -> None:
        customer = Customer.objects.create(external_id="C-1", name="Анна")

        with (
            pytest.raises(IntegrityError, match="orders_order_ordered_at_in_range"),
            transaction.atomic(),
        ):
            Order.objects.create(
                number="ORD-1", customer=customer, status="new", ordered_at=ordered_at
            )

    def test_protects_category_with_products(self) -> None:
        upsert_products([ProductData("SKU-1", "Товар", "Категория")])

        with pytest.raises(ProtectedError):
            Category.objects.get().delete()
