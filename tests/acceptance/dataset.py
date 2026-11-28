"""Эталонный набор данных приёмочных тестов и посчитанные вручную ожидания.

Числа ниже посчитаны руками по таблице из docs/testing.md, а не кодом приложения:
так тест проверяет реализацию, а не повторяет её.
"""

from datetime import datetime

HEADERS = (
    "order_number",
    "ordered_at",
    "status",
    "customer_id",
    "customer_name",
    "customer_email",
    "customer_city",
    "product_sku",
    "product_name",
    "category",
    "quantity",
    "unit_price",
)

ANNA = ("C-1", "Анна Смирнова", "anna@example.com", "Москва")
BORIS = ("C-2", "Борис Петров", "boris@example.com", "Казань")
VERA = ("C-3", "Вера Иванова", "vera@example.com", "Москва")

PHONE = ("SKU-PHONE", "Смартфон X", "Электроника")
CABLE = ("SKU-CABLE", "USB-кабель", "Электроника")
CLEAN_CODE = ("SKU-BOOK-1", "Чистый код", "Книги")
CODE_COMPLETE = ("SKU-BOOK-2", "Совершенный код", "Книги")
SHIRT = ("SKU-SHIRT", "Футболка", "Одежда")


def row(
    number: str,
    ordered_at: object,
    status: str,
    customer: tuple[object, object, object, object],
    product: tuple[object, object, object],
    quantity: object,
    unit_price: object,
) -> tuple[object, ...]:
    """Строка файла в порядке HEADERS."""
    return (number, ordered_at, status, *customer, *product, quantity, unit_price)


ORD_1 = (
    row("ORD-1", datetime(2026, 1, 10, 10, 0), "delivered", ANNA, PHONE, 1, 50000),
    row("ORD-1", datetime(2026, 1, 10, 10, 0), "delivered", ANNA, CABLE, 2, 500),
)
ORD_2 = (
    row("ORD-2", datetime(2026, 1, 15, 12, 30), "paid", BORIS, CLEAN_CODE, 1, 1500),
    row("ORD-2", datetime(2026, 1, 15, 12, 30), "paid", BORIS, CODE_COMPLETE, 1, 2000),
)
ORD_3 = (
    row("ORD-3", datetime(2026, 1, 20, 9, 0), "shipped", ANNA, CABLE, 3, 500),
    row("ORD-3", datetime(2026, 1, 20, 9, 0), "shipped", ANNA, SHIRT, 2, 1200),
)
ORD_4 = (
    row("ORD-4", datetime(2026, 2, 5, 18, 45), "delivered", VERA, CLEAN_CODE, 2, 1500),
    row("ORD-4", datetime(2026, 2, 5, 18, 45), "delivered", VERA, SHIRT, 1, 1200),
)
ORD_5 = (row("ORD-5", datetime(2026, 2, 10, 11, 0), "cancelled", BORIS, PHONE, 1, 50000),)
ORD_6 = (row("ORD-6", datetime(2026, 2, 20, 14, 0), "new", VERA, CABLE, 1, 450.0),)

ROWS = (*ORD_1, *ORD_2, *ORD_3, *ORD_4, *ORD_5, *ORD_6)

# ----------------------------------------------------------------------------- data
ORDERS_COUNT = 6
PRODUCTS_COUNT = 5
CATEGORIES_COUNT = 3
CUSTOMERS_COUNT = 3

ORDER_TOTALS = {
    "ORD-1": "51000.00",
    "ORD-2": "3500.00",
    "ORD-3": "3900.00",
    "ORD-4": "4200.00",
    "ORD-5": "50000.00",
    "ORD-6": "450.00",
}
ORDER_ITEMS_COUNT = {"ORD-1": 2, "ORD-2": 2, "ORD-3": 2, "ORD-4": 2, "ORD-5": 1, "ORD-6": 1}
ORDERS_NEWEST_FIRST = ["ORD-6", "ORD-5", "ORD-4", "ORD-3", "ORD-2", "ORD-1"]
ORDERS_BY_TOTAL_ASC = ["ORD-6", "ORD-2", "ORD-3", "ORD-4", "ORD-5", "ORD-1"]

# ------------------------------------------------------------------------ analytics
# Отменённый ORD-5 не участвует ни в одном отчёте.
SUMMARY = {
    "total_revenue": "63050.00",
    "orders_count": 5,
    "items_sold": 14,
    "customers_count": 3,
    "average_order_value": "12610.00",
}

TOP_BY_REVENUE = [
    {"sku": "SKU-PHONE", "revenue": "50000.00", "quantity_sold": 1, "orders_count": 1},
    {"sku": "SKU-BOOK-1", "revenue": "4500.00", "quantity_sold": 3, "orders_count": 2},
    {"sku": "SKU-SHIRT", "revenue": "3600.00", "quantity_sold": 3, "orders_count": 2},
    {"sku": "SKU-CABLE", "revenue": "2950.00", "quantity_sold": 6, "orders_count": 3},
    {"sku": "SKU-BOOK-2", "revenue": "2000.00", "quantity_sold": 1, "orders_count": 1},
]
# При равенстве количества — по sku по возрастанию.
TOP_BY_QUANTITY_SKUS = ["SKU-CABLE", "SKU-BOOK-1", "SKU-SHIRT", "SKU-BOOK-2", "SKU-PHONE"]

CATEGORIES_REPORT = [
    {"category_name": "Электроника", "revenue": "52950.00", "quantity_sold": 7, "orders_count": 3},
    {"category_name": "Книги", "revenue": "6500.00", "quantity_sold": 4, "orders_count": 2},
    {"category_name": "Одежда", "revenue": "3600.00", "quantity_sold": 3, "orders_count": 2},
]

REVENUE_BY_MONTH = [
    {"period": "2026-01-01", "revenue": "58400.00", "orders_count": 3},
    {"period": "2026-02-01", "revenue": "4650.00", "orders_count": 2},
]
REVENUE_BY_WEEK = [
    {"period": "2026-01-05", "revenue": "51000.00", "orders_count": 1},
    {"period": "2026-01-12", "revenue": "3500.00", "orders_count": 1},
    {"period": "2026-01-19", "revenue": "3900.00", "orders_count": 1},
    {"period": "2026-02-02", "revenue": "4200.00", "orders_count": 1},
    {"period": "2026-02-16", "revenue": "450.00", "orders_count": 1},
]
REVENUE_BY_DAY = [
    {"period": "2026-01-10", "revenue": "51000.00", "orders_count": 1},
    {"period": "2026-01-15", "revenue": "3500.00", "orders_count": 1},
    {"period": "2026-01-20", "revenue": "3900.00", "orders_count": 1},
    {"period": "2026-02-05", "revenue": "4200.00", "orders_count": 1},
    {"period": "2026-02-20", "revenue": "450.00", "orders_count": 1},
]
