"""Колонки файла заказов и валидация строки → `OrderRow` (docs/import.md#колонки).

Модуль ничего не знает ни о файлах, ни о БД: на вход — заголовок и «сырые» значения,
на выходе — типизированная строка или ошибки по полям.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Final

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
)
from pydantic_core import ErrorDetails, PydanticCustomError

from apps.imports.exceptions import InvalidHeaderError
from apps.imports.readers.base import RawRow, is_blank
from apps.orders.models import OrderStatus

# ------------------------------------------------------------------------------ columns


@dataclass(frozen=True, slots=True)
class Column:
    field: str
    aliases: tuple[str, ...] = ()
    required: bool = True


COLUMNS: Final = (
    Column("order_number", ("Номер заказа",)),
    Column("ordered_at", ("Дата заказа",)),
    Column("status", ("Статус",)),
    Column("customer_id", ("ID покупателя",)),
    Column("customer_name", ("Покупатель",)),
    Column("customer_email", ("Email",), required=False),
    Column("customer_city", ("Город",), required=False),
    Column("product_sku", ("Артикул", "SKU")),
    Column("product_name", ("Товар",)),
    Column("category", ("Категория",)),
    Column("quantity", ("Количество",)),
    Column("unit_price", ("Цена",)),
)


def normalize_header(value: object) -> str:
    """Без учёта регистра, с обрезанными краями и схлопнутыми пробелами."""
    return " ".join(str(value).split()).casefold() if value is not None else ""


_FIELD_BY_HEADER: Final = {
    normalize_header(name): column.field
    for column in COLUMNS
    for name in (column.field, *column.aliases)
}


def map_columns(header: Sequence[object]) -> dict[str, int]:
    """Сопоставляет заголовки с полями: `{поле: индекс колонки}`. Лишние колонки игнорируются."""
    positions: dict[str, list[int]] = {}
    for index, cell in enumerate(header):
        if field := _FIELD_BY_HEADER.get(normalize_header(cell)):
            positions.setdefault(field, []).append(index)

    if duplicated := [field for field, indexes in positions.items() if len(indexes) > 1]:
        raise InvalidHeaderError(
            f"Несколько колонок сопоставлены с одним полем: {', '.join(duplicated)}."
        )
    if missing := [c.field for c in COLUMNS if c.required and c.field not in positions]:
        raise InvalidHeaderError(f"Нет обязательных колонок: {', '.join(missing)}.")
    return {field: indexes[0] for field, indexes in positions.items()}


# ------------------------------------------------------------------------- value parsing


def _to_identifier(value: object) -> object:
    """Числа из Excel превращаются в строку без `.0`: 1001.0 → "1001"."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return value


def _to_aware_datetime(value: object) -> object:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, time.min)
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip())
        except ValueError:
            raise PydanticCustomError(
                "datetime_format",
                "Ожидается дата Excel или строка ISO 8601, например 2026-01-31T10:00:00.",
            ) from None
    else:
        raise PydanticCustomError("datetime_type", "Ожидается дата или дата и время.")
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


_ALLOWED_STATUSES: Final = ", ".join(OrderStatus.values)


def _to_status(value: object) -> OrderStatus:
    normalized = value.strip().lower() if isinstance(value, str) else None
    if normalized is None or normalized not in OrderStatus.values:
        raise PydanticCustomError(
            "order_status", "Допустимые значения: {allowed}.", {"allowed": _ALLOWED_STATUSES}
        )
    return OrderStatus(normalized)


def _parse_decimal(value: str) -> Decimal:
    cleaned = value.strip().replace("\xa0", "").replace(" ", "").replace(",", ".")
    try:
        number = Decimal(cleaned)
    except InvalidOperation:
        raise PydanticCustomError("decimal_parsing", "Ожидается число.") from None
    if not number.is_finite():
        raise PydanticCustomError("decimal_parsing", "Ожидается число.")
    return number


def _to_integer(value: object) -> object:
    """`3`, `3.0`, `"3"` → 3; `2.5` и `"abc"` — ошибка."""
    if isinstance(value, bool):
        raise PydanticCustomError("int_type", "Ожидается целое число.")
    if isinstance(value, float | str):
        number = _parse_decimal(value) if isinstance(value, str) else Decimal(repr(value))
        if not number.is_finite() or number != number.to_integral_value():
            raise PydanticCustomError("int_type", "Ожидается целое число.")
        return int(number)
    return value


def _to_decimal(value: object) -> object:
    """Excel хранит числа как float: берём кратчайшее представление (500.5, а не 500.4999…)."""
    if isinstance(value, bool):
        raise PydanticCustomError("decimal_type", "Ожидается число.")
    if isinstance(value, float):
        return _parse_decimal(repr(value))
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        return _parse_decimal(value)
    return value


def _validate_email(value: str) -> str:
    if value:
        try:
            validate_email(value)
        except DjangoValidationError:
            raise PydanticCustomError("email", "Некорректный email.") from None
    return value


Identifier = Annotated[
    str, BeforeValidator(_to_identifier), StringConstraints(min_length=1, max_length=64)
]
Text = Annotated[str, StringConstraints(min_length=1, max_length=255)]
OptionalText = Annotated[str, StringConstraints(max_length=255)]


class OrderRow(BaseModel):
    """Валидная строка файла: позиция заказа с атрибутами заказа, покупателя и товара."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True, coerce_numbers_to_str=True)

    order_number: Identifier
    ordered_at: Annotated[datetime, BeforeValidator(_to_aware_datetime)]
    status: Annotated[OrderStatus, BeforeValidator(_to_status)]
    customer_id: Identifier
    customer_name: Text
    customer_email: Annotated[OptionalText, AfterValidator(_validate_email)] = ""
    customer_city: OptionalText = ""
    product_sku: Identifier
    product_name: Text
    category: Text
    quantity: Annotated[int, BeforeValidator(_to_integer), Field(gt=0, le=2_147_483_647)]
    unit_price: Annotated[
        Decimal, BeforeValidator(_to_decimal), Field(ge=0, max_digits=12, decimal_places=2)
    ]


# ------------------------------------------------------------------------------ errors

#: Сообщения pydantic по типу ошибки — по-русски; плейсхолдеры берутся из `ctx` ошибки.
_MESSAGES: Final = {
    "missing": "Обязательное поле.",
    "string_type": "Ожидается строка.",
    "string_too_short": "Обязательное поле.",
    "string_too_long": "Не более {max_length} символов.",
    # длина после BeforeValidator проверяется общим валидатором too_short/too_long
    "too_short": "Обязательное поле.",
    "too_long": "Не более {max_length} символов.",
    "greater_than": "Должно быть больше {gt}.",
    "greater_than_equal": "Должно быть не меньше {ge}.",
    "less_than_equal": "Должно быть не больше {le}.",
    "int_type": "Ожидается целое число.",
    "int_parsing": "Ожидается целое число.",
    "decimal_type": "Ожидается число.",
    "decimal_parsing": "Ожидается число.",
    "decimal_max_digits": "Не более {max_digits} цифр.",
    "decimal_max_places": "Не более {decimal_places} знаков после запятой.",
    "decimal_whole_digits": "Не более {whole_digits} цифр до запятой.",
}


@dataclass(frozen=True, slots=True)
class RowError:
    row_number: int
    errors: dict[str, list[str]]


def _message(error: ErrorDetails) -> str:
    template = _MESSAGES.get(error["type"])
    if template is None:
        return error["msg"]
    context: dict[str, Any] = dict(error.get("ctx") or {})
    return template.format(**context)


def format_errors(exc: ValidationError) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}
    for error in exc.errors():
        field = str(error["loc"][0]) if error["loc"] else "non_field_errors"
        errors.setdefault(field, []).append(_message(error))
    return errors


# ------------------------------------------------------------------------------ parser


class OrderRowParser:
    """Превращает «сырые» строки таблицы в `OrderRow` или `RowError`.

    Колонки сопоставляются один раз при создании парсера: ошибка в заголовке
    (`InvalidHeaderError`) — это ошибка уровня файла.
    """

    def __init__(self, header: Sequence[object]) -> None:
        self._columns = map_columns(header)

    def parse(self, row: RawRow) -> OrderRow | RowError:
        data = {
            field: row.values[index]
            for field, index in self._columns.items()
            if index < len(row.values) and not is_blank(row.values[index])
        }
        try:
            return OrderRow.model_validate(data)
        except ValidationError as exc:
            return RowError(row_number=row.number, errors=format_errors(exc))
