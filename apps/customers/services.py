"""Сценарии записи покупателей."""

from collections.abc import Iterable
from dataclasses import dataclass

from apps.common.upsert import bulk_upsert
from apps.customers.models import Customer


@dataclass(frozen=True, slots=True)
class CustomerData:
    external_id: str
    name: str
    email: str = ""
    city: str = ""


def upsert_customers(customers: Iterable[CustomerData]) -> dict[str, int]:
    """Upsert покупателей по `external_id`. Возвращает `{external_id: id}`."""
    saved = bulk_upsert(
        Customer,
        (
            Customer(external_id=c.external_id, name=c.name, email=c.email, city=c.city)
            for c in customers
        ),
        unique_fields=["external_id"],
        update_fields=["name", "email", "city"],
    )
    return {customer.external_id: customer.pk for customer in saved}
