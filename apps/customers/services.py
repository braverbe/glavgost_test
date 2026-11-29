"""Сценарии записи покупателей."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Final

from apps.common.upsert import bulk_upsert
from apps.customers.models import Customer


@dataclass(frozen=True, slots=True)
class CustomerData:
    external_id: str
    name: str
    email: str = ""
    city: str = ""


#: Необязательные поля: пустое значение во входных данных не затирает сохранённое.
OPTIONAL_FIELDS: Final = ("email", "city")


def upsert_customers(customers: Iterable[CustomerData]) -> dict[str, int]:
    """Upsert покупателей по `external_id`. Возвращает `{external_id: id}`.

    Имя обновляется всегда (побеждает последняя строка). `email` и `city` — только
    непустыми значениями: внутри входных данных побеждает последнее непустое значение,
    а пустое не стирает уже сохранённое (ADR-0003).

    Не больше четырёх запросов: первый проходит по всем покупателям в порядке ключей
    (вставляет новых, обновляет имя и тем самым берёт блокировки строк в глобальном
    порядке), следующие обновляют заполненные необязательные поля — по одному запросу
    на каждый набор заполненных полей.
    """
    merged = _merge_last_non_empty(customers)
    if not merged:
        return {}

    saved = bulk_upsert(
        Customer,
        (_to_model(customer) for customer in merged),
        unique_fields=["external_id"],
        update_fields=["name"],
    )
    for filled_fields in (("email",), ("city",), ("email", "city")):
        group = [c for c in merged if _filled(c) == filled_fields]
        if group:
            bulk_upsert(
                Customer,
                (_to_model(customer) for customer in group),
                unique_fields=["external_id"],
                update_fields=list(filled_fields),
            )
    return {customer.external_id: customer.pk for customer in saved}


def _merge_last_non_empty(customers: Iterable[CustomerData]) -> list[CustomerData]:
    merged: dict[str, CustomerData] = {}
    for customer in customers:
        previous = merged.get(customer.external_id)
        if previous is not None:
            customer = replace(
                customer,
                email=customer.email or previous.email,
                city=customer.city or previous.city,
            )
        merged[customer.external_id] = customer
    return list(merged.values())


def _filled(customer: CustomerData) -> tuple[str, ...]:
    return tuple(field for field in OPTIONAL_FIELDS if getattr(customer, field))


def _to_model(customer: CustomerData) -> Customer:
    return Customer(
        external_id=customer.external_id,
        name=customer.name,
        email=customer.email,
        city=customer.city,
    )
