"""Деньги: одна точность для всех денежных значений проекта."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from django.db import models

DECIMAL_PLACES: Final = 2
CENT: Final = Decimal(1).scaleb(-DECIMAL_PLACES)
ZERO: Final = Decimal(0).quantize(CENT)


def money_expression_field() -> models.DecimalField[Decimal, Decimal]:
    """Тип денежного выражения в запросе (сумма, `Coalesce`).

    Разрядность не ограничена: колонки ограничены (`unit_price`, `total_price`), но сумма
    многих позиций может оказаться больше любой из них.
    """
    return models.DecimalField(max_digits=None, decimal_places=DECIMAL_PLACES)


def round_money(value: Decimal) -> Decimal:
    """Коммерческое округление до копеек (0.125 → 0.13)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)
