"""Генерация правдоподобной истории заказов для демонстрации и нагрузочной проверки.

Детерминирована (`seed`) и потоковая: строки не накапливаются в памяти,
поэтому можно сгенерировать файл на миллионы строк.
"""

import random
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Final

from openpyxl import Workbook

from apps.imports.schemas import COLUMNS
from apps.orders.models import OrderStatus

#: Заголовки как в выгрузке интернет-магазина — первые алиасы колонок (docs/import.md).
HEADERS: Final = tuple(column.aliases[0] for column in COLUMNS)

CENT: Final = Decimal("0.01")
# В ячейках Excel нет часового пояса: даты пишутся naive и при импорте читаются как UTC.
PERIOD_START: Final = datetime(2025, 1, 1)  # noqa: DTZ001
PERIOD_END: Final = datetime(2026, 11, 1)  # noqa: DTZ001

CATEGORIES: Final[dict[str, tuple[tuple[str, ...], tuple[int, int]]]] = {
    # категория: (типы товаров, диапазон базовой цены в рублях)
    "Электроника": (("Смартфон", "Наушники", "Планшет", "Умные часы", "Power bank"), (990, 89990)),
    "Бытовая техника": (("Чайник", "Пылесос", "Микроволновка", "Кофемашина"), (1490, 49990)),
    "Книги": (("Роман", "Детектив", "Учебник", "Справочник", "Комикс"), (290, 2490)),
    "Одежда": (("Футболка", "Джинсы", "Куртка", "Свитер", "Платье"), (590, 14990)),
    "Обувь": (("Кроссовки", "Ботинки", "Сандалии", "Туфли"), (1490, 19990)),
    "Спорт и отдых": (("Гантели", "Коврик для йоги", "Велошлем", "Палатка"), (790, 24990)),
    "Игрушки": (("Конструктор", "Пазл", "Мягкая игрушка", "Настольная игра"), (390, 9990)),
    "Красота и здоровье": (("Шампунь", "Крем для рук", "Зубная щётка", "Витамины"), (190, 3990)),
    "Дом и сад": (("Сковорода", "Набор полотенец", "Лампа", "Плед"), (490, 7990)),
    "Канцелярия": (("Блокнот", "Ручка", "Маркер", "Папка"), (49, 990)),
    "Зоотовары": (("Корм для кошек", "Лежанка", "Когтеточка", "Поводок"), (190, 4990)),
    "Автотовары": (("Видеорегистратор", "Автокресло", "Компрессор"), (990, 29990)),
}  # fmt: skip
BRANDS: Final = ("Nord", "Vega", "Orion", "Atlas", "Lumen", "Terra", "Polar", "Zenit", "Sigma")
FIRST_NAMES: Final = {
    "m": ("Александр", "Дмитрий", "Максим", "Иван", "Артём", "Никита", "Михаил", "Егор"),
    "f": ("Анна", "Мария", "Елена", "Ольга", "Дарья", "Екатерина", "Наталья", "Вера"),
}
LAST_NAMES: Final = ("Иванов", "Смирнов", "Кузнецов", "Попов", "Соколов", "Лебедев", "Козлов")
CITIES: Final = (
    "Москва", "Санкт-Петербург", "Казань", "Новосибирск", "Екатеринбург",
    "Нижний Новгород", "Самара", "Краснодар", "Воронеж", "Пермь",
)  # fmt: skip
STATUS_WEIGHTS: Final = {
    OrderStatus.DELIVERED: 55,
    OrderStatus.NEW: 12,
    OrderStatus.PAID: 12,
    OrderStatus.SHIPPED: 11,
    OrderStatus.CANCELLED: 10,
}
QUANTITY_WEIGHTS: Final = {1: 60, 2: 20, 3: 10, 4: 5, 5: 5}
MAX_ITEMS_PER_ORDER: Final = 5


@dataclass(frozen=True, slots=True)
class _Product:
    sku: str
    name: str
    category: str
    base_price: Decimal


@dataclass(frozen=True, slots=True)
class _Customer:
    external_id: str
    name: str
    email: str
    city: str


def generate_order_rows(
    *, rows: int, seed: int = 42, invalid_ratio: float = 0.0
) -> Iterator[tuple[object, ...]]:
    """Строки в порядке `HEADERS`. Доля `invalid_ratio` строк намеренно испорчена."""
    rng = random.Random(seed)  # noqa: S311 — демо-данные, не криптография
    products = _make_products(rng, count=min(max(rows // 100, 50), 5_000))
    customers = _make_customers(rng, count=max(rows // 20, 10))
    period_seconds = int((PERIOD_END - PERIOD_START).total_seconds())
    statuses, status_weights = list(STATUS_WEIGHTS), list(STATUS_WEIGHTS.values())
    quantities, quantity_weights = list(QUANTITY_WEIGHTS), list(QUANTITY_WEIGHTS.values())

    produced = 0
    order_index = 0
    while produced < rows:
        order_index += 1
        number = f"ORD-{order_index:07d}"
        customer = rng.choice(customers)
        ordered_at = PERIOD_START + timedelta(seconds=rng.randrange(period_seconds))
        status = rng.choices(statuses, status_weights)[0]
        items_count = min(rng.randint(1, MAX_ITEMS_PER_ORDER), rows - produced)
        for product in rng.sample(products, k=items_count):
            unit_price = (product.base_price * rng.randint(90, 110) / 100).quantize(CENT)
            values: list[object] = [
                number,
                ordered_at,
                status.value,
                customer.external_id,
                customer.name,
                customer.email,
                customer.city,
                product.sku,
                product.name,
                product.category,
                rng.choices(quantities, quantity_weights)[0],
                unit_price,
            ]
            if invalid_ratio and rng.random() < invalid_ratio:
                _corrupt(values, rng)
            yield tuple(values)
            produced += 1


def write_orders_file(
    path: Path,
    *,
    rows: int,
    seed: int = 42,
    invalid_ratio: float = 0.0,
    on_progress: Callable[[int], None] | None = None,
    progress_every: int = 50_000,
) -> None:
    """Пишет .xlsx в write-only режиме openpyxl: память не зависит от числа строк."""
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Заказы")
    sheet.append(HEADERS)
    for written, values in enumerate(
        generate_order_rows(rows=rows, seed=seed, invalid_ratio=invalid_ratio), start=1
    ):
        sheet.append(values)
        if on_progress and written % progress_every == 0:
            on_progress(written)
    workbook.save(path)


def _make_products(rng: random.Random, *, count: int) -> list[_Product]:
    products = []
    categories = list(CATEGORIES.items())
    for index in range(1, count + 1):
        category, (kinds, (min_price, max_price)) = categories[index % len(categories)]
        name = f"{rng.choice(kinds)} {rng.choice(BRANDS)} {rng.randint(100, 999)}"
        price = Decimal(rng.randint(min_price, max_price)) - Decimal("0.01")
        products.append(_Product(f"SKU-{index:06d}", name, category, max(price, CENT)))
    return products


def _make_customers(rng: random.Random, *, count: int) -> list[_Customer]:
    customers = []
    for index in range(1, count + 1):
        gender = rng.choice(("m", "f"))
        last_name = rng.choice(LAST_NAMES) + ("а" if gender == "f" else "")
        name = f"{rng.choice(FIRST_NAMES[gender])} {last_name}"
        customers.append(
            _Customer(f"C-{index:07d}", name, f"customer{index}@example.com", rng.choice(CITIES))
        )
    return customers


_FIELD_INDEX: Final = {column.field: index for index, column in enumerate(COLUMNS)}
_CORRUPTIONS: Final[tuple[tuple[str, object], ...]] = (
    ("quantity", 0),
    ("unit_price", "бесплатно"),
    ("product_sku", None),
    ("ordered_at", "не дата"),
    ("status", "lost"),
)


def _corrupt(values: list[object], rng: random.Random) -> None:
    field, bad_value = rng.choice(_CORRUPTIONS)
    values[_FIELD_INDEX[field]] = bad_value
