"""Сценарии записи каталога."""

from collections.abc import Iterable
from dataclasses import dataclass

from apps.catalog.models import Category, Product
from apps.common.upsert import bulk_upsert


@dataclass(frozen=True, slots=True)
class ProductData:
    sku: str
    name: str
    category_name: str


def upsert_categories(names: Iterable[str]) -> dict[str, int]:
    """Создаёт недостающие категории и возвращает `{name: id}` для всех переданных.

    `update_fields=["name"]` — no-op обновление: без него `ON CONFLICT DO NOTHING`
    не вернул бы id уже существующих строк.
    """
    categories = bulk_upsert(
        Category,
        (Category(name=name) for name in names),
        unique_fields=["name"],
        update_fields=["name"],
    )
    return {category.name: category.pk for category in categories}


def upsert_products(products: Iterable[ProductData]) -> dict[str, int]:
    """Upsert товаров (и их категорий) по `sku`. Возвращает `{sku: id}`."""
    latest = {product.sku: product for product in products}
    category_ids = upsert_categories(product.category_name for product in latest.values())
    saved = bulk_upsert(
        Product,
        (
            Product(sku=p.sku, name=p.name, category_id=category_ids[p.category_name])
            for p in latest.values()
        ),
        unique_fields=["sku"],
        update_fields=["name", "category"],
    )
    return {product.sku: product.pk for product in saved}
