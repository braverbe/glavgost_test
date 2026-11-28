"""Колонки файла заказов и валидация строки → `OrderRow` (docs/import.md#колонки).

Модуль ничего не знает ни о файлах, ни о БД: на вход — заголовок и «сырые» значения,
на выходе — типизированная строка или ошибки по полям.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Final

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import models
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    ValidationInfo,
    field_validator,
)
from pydantic_core import ErrorDetails, PydanticCustomError

from apps.catalog.models import Category, Product
from apps.customers.models import Customer
from apps.imports.exceptions import InvalidHeaderError
from apps.imports.readers.base import RawRow, is_blank
from apps.orders.models import ORDERED_AT_MAX, ORDERED_AT_MIN, Order, OrderItem, OrderStatus

# ------------------------------------------------------------------------------ columns


@dataclass(frozen=True, slots=True)
class Column:
    field: str
    aliases: tuple[str, ...] = ()
    required: bool = True


#: Первый алиас — заголовок в сгенерированном файле (sample_data). Новое название колонки —
#: ещё одна строка здесь (ADR-0009); регистр, пробелы, `_` и `-` значения не имеют.
COLUMNS: Final = (
    Column("order_number", ("Номер заказа", "№ заказа", "order_id", "order_no")),
    Column("ordered_at", ("Дата заказа", "Дата", "order_date", "date")),
    Column("status", ("Статус", "Статус заказа", "order_status", "state")),
    Column("customer_id", ("ID покупателя", "ID клиента", "client_id")),
    Column("customer_name", ("Покупатель", "Клиент", "customer", "client", "client_name")),
    Column("customer_email", ("Email", "E-mail", "Почта"), required=False),
    Column("customer_city", ("Город", "city"), required=False),
    Column("product_sku", ("Артикул", "SKU", "Код товара", "product_code")),
    Column("product_name", ("Товар", "Наименование", "product")),
    Column("category", ("Категория", "Категория товара", "category_name", "product_category")),
    Column("quantity", ("Количество", "Кол-во", "qty")),
    Column("unit_price", ("Цена", "Цена за единицу", "price")),
)

_HEADER_SEPARATORS: Final = str.maketrans("_-", "  ")


def normalize_header(value: object) -> str:
    """Без учёта регистра; пробелы, `_` и `-` равнозначны, повторы схлопнуты, края обрезаны."""
    if value is None:
        return ""
    return " ".join(str(value).translate(_HEADER_SEPARATORS).split()).casefold()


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

    if duplicated := {field: indexes for field, indexes in positions.items() if len(indexes) > 1}:
        conflicts = (
            f"{field} ({', '.join(f'«{str(header[index]).strip()}»' for index in indexes)})"
            for field, indexes in duplicated.items()
        )
        raise InvalidHeaderError(
            f"Несколько колонок сопоставлены с одним полем: {', '.join(conflicts)}."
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


_RUSSIAN_DATETIME: Final = re.compile(
    r"(\d{1,2})\.(\d{1,2})\.(\d{4})(?: (\d{1,2}):(\d{2})(?::(\d{2}))?)?", re.ASCII
)


def _parse_datetime(value: str) -> datetime:
    """ISO 8601 или `31.01.2026[ 10:00[:00]]`. Бросает `ValueError`."""
    if match := _RUSSIAN_DATETIME.fullmatch(value):
        day, month, year, hour, minute, second = (int(part or 0) for part in match.groups())
        return datetime(year, month, day, hour, minute, second, tzinfo=UTC)
    return datetime.fromisoformat(value)


def _to_utc_datetime(value: object) -> object:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, date):
        parsed = datetime.combine(value, time.min)
    elif isinstance(value, str):
        try:
            parsed = _parse_datetime(value.strip())
        except ValueError:
            raise PydanticCustomError(
                "datetime_format",
                "Ожидается дата Excel или строка вида 2026-01-31T10:00:00 либо 31.01.2026 10:00.",
            ) from None
    else:
        raise PydanticCustomError("datetime_type", "Ожидается дата или дата и время.")
    aware = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    # Диапазон проверяется до перевода в UTC: у границ datetime перевод бросил бы OverflowError.
    if not ORDERED_AT_MIN <= aware < ORDERED_AT_MAX:
        raise PydanticCustomError(
            "datetime_out_of_range",
            "Дата должна быть с {first_year} по {last_year} год (UTC).",
            {"first_year": ORDERED_AT_MIN.year, "last_year": ORDERED_AT_MAX.year - 1},
        )
    return aware.astimezone(UTC)


def _normalize_status(value: str) -> str:
    return value.strip().casefold().replace("ё", "е")


_ALLOWED_STATUSES: Final = ", ".join(OrderStatus.values)
#: Статус узнаётся по значению (`paid`) и по русскому названию из модели (`Оплачен`).
_STATUS_BY_NAME: Final = {
    _normalize_status(name): status
    for status in OrderStatus
    for name in (status.value, status.label)
}


def _to_status(value: object) -> OrderStatus:
    status = _STATUS_BY_NAME.get(_normalize_status(value)) if isinstance(value, str) else None
    if status is None:
        raise PydanticCustomError(
            "order_status", "Допустимые значения: {allowed}.", {"allowed": _ALLOWED_STATUSES}
        )
    return status


def _parse_decimal(value: str) -> Decimal:
    cleaned = "".join(value.split()).replace(",", ".")  # split() знает и неразрывные пробелы
    try:
        number = Decimal(cleaned)
    except InvalidOperation:
        raise PydanticCustomError("decimal_parsing", "Ожидается число.") from None
    if not number.is_finite():
        raise PydanticCustomError("decimal_parsing", "Ожидается число.")
    return number


def _float_to_decimal(value: float) -> Decimal:
    """float из ячейки → Decimal с 15 значащими цифрами — это точность самого Excel.

    Результат формулы хранится с «хвостом» двоичной дроби (59.970000000000006), хотя Excel
    показывает 59.97. Настоящие знаки (12.345) сохраняются: деньги здесь не округляются.
    """
    return Decimal(format(value, ".15g"))


#: Заведомо больше любой целой колонки БД.
_MAX_INTEGER_DIGITS: Final = 20


def _to_integer(value: object) -> object:
    """`3`, `3.0`, `"3"` → 3; `2.5` и `"abc"` — ошибка."""
    if isinstance(value, bool):
        raise PydanticCustomError("int_type", "Ожидается целое число.")
    if isinstance(value, float | str):
        number = _parse_decimal(value) if isinstance(value, str) else _float_to_decimal(value)
        if not number.is_finite():
            raise PydanticCustomError("int_type", "Ожидается целое число.")
        # Порядок проверяется до int(): `int(Decimal("1e9000000"))` считается минутами внутри
        # одного вызова C, и мягкий лимит времени задачи не может его прервать.
        if number.adjusted() >= _MAX_INTEGER_DIGITS:
            raise PydanticCustomError(
                "int_too_large", "Не более {max_digits} цифр.", {"max_digits": _MAX_INTEGER_DIGITS}
            )
        if number != number.to_integral_value():
            raise PydanticCustomError("int_type", "Ожидается целое число.")
        return int(number)
    return value


#: Только рубли: сумма в другой валюте молча исказила бы выручку.
_ROUBLE_SUFFIXES: Final = ("₽", "руб.", "руб", "р.")


def _without_roubles(value: str) -> str:
    text = value.strip()
    for suffix in _ROUBLE_SUFFIXES:
        if text[-len(suffix) :].lower() == suffix:
            return text[: -len(suffix)]
    return text


def _to_decimal(value: object) -> object:
    if isinstance(value, bool):
        raise PydanticCustomError("decimal_type", "Ожидается число.")
    if isinstance(value, float):
        number = _float_to_decimal(value)
        if not number.is_finite():
            raise PydanticCustomError("decimal_parsing", "Ожидается число.")
        return number
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        return _parse_decimal(_without_roubles(value))
    return value


def _validate_email(value: str) -> str:
    if value:
        try:
            validate_email(value)
        except DjangoValidationError:
            raise PydanticCustomError("email", "Некорректный email.") from None
    return value


# ---------------------------------------------------------------- limits of DB columns
# Лимиты берутся из полей моделей, а не дублируются числами: строка, прошедшая схему,
# гарантированно помещается в таблицы. Иначе одна такая строка роняет весь чанк ошибкой БД
# вместо понятной ошибки строки.


def _max_length(model: type[models.Model], field_name: str) -> int:
    field = model._meta.get_field(field_name)
    if not isinstance(field, models.Field) or field.max_length is None:
        raise TypeError(f"{model.__name__}.{field_name}: у поля нет max_length")
    return field.max_length


def _decimal_field(model: type[models.Model], field_name: str) -> models.DecimalField[Any, Any]:
    field = model._meta.get_field(field_name)
    target = field.output_field if isinstance(field, models.GeneratedField) else field
    if not isinstance(target, models.DecimalField) or target.max_digits is None:
        raise TypeError(f"{model.__name__}.{field_name}: ожидается DecimalField с max_digits")
    return target


_UNIT_PRICE: Final = _decimal_field(OrderItem, "unit_price")
_LINE_TOTAL: Final = _decimal_field(OrderItem, "total_price")
#: Наибольшая сумма позиции, которая помещается в `OrderItem.total_price`.
MAX_LINE_TOTAL: Final = Decimal(10) ** (
    (_LINE_TOTAL.max_digits or 0) - _LINE_TOTAL.decimal_places
) - Decimal(1).scaleb(-_LINE_TOTAL.decimal_places)
#: `PositiveIntegerField` в PostgreSQL — `integer`.
MAX_QUANTITY: Final = 2_147_483_647

ORDER_NUMBER_MAX_LENGTH: Final = _max_length(Order, "number")

Identifier = Annotated[str, BeforeValidator(_to_identifier), StringConstraints(min_length=1)]
RequiredText = Annotated[str, StringConstraints(min_length=1)]


class OrderRow(BaseModel):
    """Валидная строка файла: позиция заказа с атрибутами заказа, покупателя и товара."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True, coerce_numbers_to_str=True)

    order_number: Identifier = Field(max_length=ORDER_NUMBER_MAX_LENGTH)
    ordered_at: Annotated[datetime, BeforeValidator(_to_utc_datetime)]
    status: Annotated[OrderStatus, BeforeValidator(_to_status)]
    customer_id: Identifier = Field(max_length=_max_length(Customer, "external_id"))
    customer_name: RequiredText = Field(max_length=_max_length(Customer, "name"))
    customer_email: Annotated[str, AfterValidator(_validate_email)] = Field(
        "", max_length=_max_length(Customer, "email")
    )
    customer_city: str = Field("", max_length=_max_length(Customer, "city"))
    product_sku: Identifier = Field(max_length=_max_length(Product, "sku"))
    product_name: RequiredText = Field(max_length=_max_length(Product, "name"))
    category: RequiredText = Field(max_length=_max_length(Category, "name"))
    quantity: Annotated[int, BeforeValidator(_to_integer)] = Field(gt=0, le=MAX_QUANTITY)
    unit_price: Annotated[Decimal, BeforeValidator(_to_decimal)] = Field(
        ge=0, max_digits=_UNIT_PRICE.max_digits, decimal_places=_UNIT_PRICE.decimal_places
    )

    @field_validator("unit_price")
    @classmethod
    def _line_total_fits_database(cls, unit_price: Decimal, info: ValidationInfo) -> Decimal:
        quantity = info.data.get("quantity")  # нет — значит, количество уже с ошибкой
        if quantity is not None and quantity * unit_price > MAX_LINE_TOTAL:
            raise PydanticCustomError(
                "line_total_too_large",
                "Сумма позиции (количество × цена) больше {max_total}.",
                {"max_total": str(MAX_LINE_TOTAL)},
            )
        return unit_price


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
    #: Номер заказа строки, если сам он корректен: по нему отклоняется весь заказ (ADR-0004).
    order_number: str | None = None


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
            return RowError(
                row_number=row.number,
                errors=format_errors(exc),
                order_number=self._order_number(row),
            )

    def _order_number(self, row: RawRow) -> str | None:
        """Номер заказа невалидной строки — если он сам проходит те же правила, что в `OrderRow`."""
        index = self._columns["order_number"]
        value = _to_identifier(row.values[index] if index < len(row.values) else None)
        if not isinstance(value, str):
            return None
        value = value.strip()
        return value if 0 < len(value) <= ORDER_NUMBER_MAX_LENGTH else None
