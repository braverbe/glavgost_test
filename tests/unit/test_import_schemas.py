"""Сопоставление заголовков и валидация значений строки файла."""

import time
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from apps.imports.exceptions import InvalidHeaderError
from apps.imports.readers import RawRow
from apps.imports.schemas import (
    COLUMNS,
    OrderRow,
    OrderRowParser,
    RowError,
    map_columns,
    normalize_header,
)
from apps.orders.models import OrderStatus

FIELDS = tuple(column.field for column in COLUMNS)
VALID = {
    "order_number": "ORD-1",
    "ordered_at": datetime(2026, 1, 10, 10, 0),
    "status": "delivered",
    "customer_id": "C-1",
    "customer_name": "Анна",
    "customer_email": "anna@example.com",
    "customer_city": "Москва",
    "product_sku": "SKU-1",
    "product_name": "Кабель",
    "category": "Электроника",
    "quantity": 2,
    "unit_price": 500,
}


def parse(**overrides: object) -> OrderRow | RowError:
    values = {**VALID, **overrides}
    parser = OrderRowParser(FIELDS)
    return parser.parse(RawRow(number=2, values=tuple(values[field] for field in FIELDS)))


def parsed(**overrides: object) -> OrderRow:
    result = parse(**overrides)
    assert isinstance(result, OrderRow), result
    return result


def errors(**overrides: object) -> dict[str, list[str]]:
    result = parse(**overrides)
    assert isinstance(result, RowError), result
    return result.errors


class TestMapColumns:
    def test_maps_fields_and_aliases_ignoring_case_spaces_and_extra_columns(self) -> None:
        header = ["Комментарий", "  номер   ЗАКАЗА ", *FIELDS[1:7], "SKU", *FIELDS[8:]]

        columns = map_columns(header)

        assert columns["order_number"] == 1
        assert columns["product_sku"] == 8
        assert "Комментарий" not in columns

    def test_optional_columns_may_be_absent(self) -> None:
        header = [f for f in FIELDS if f not in {"customer_email", "customer_city"}]

        assert set(map_columns(header)) == set(header)

    def test_reports_all_missing_required_columns(self) -> None:
        with pytest.raises(InvalidHeaderError, match="quantity, unit_price"):
            map_columns(FIELDS[:-2])

    def test_rejects_two_columns_for_one_field(self) -> None:
        with pytest.raises(InvalidHeaderError, match="product_sku"):
            map_columns([*FIELDS, "Артикул"])

    def test_conflict_names_the_columns_of_the_file(self) -> None:
        header = [*(f for f in FIELDS if f != "customer_name"), "client", " Client_Name "]

        with pytest.raises(InvalidHeaderError, match=r"customer_name \(«client», «Client_Name»\)"):
            map_columns(header)

    @pytest.mark.parametrize(
        "header",
        [
            ["order_id", "date", "state", "client_id", "client_name", "e-mail", "city",
             "SKU", "product", "category_name", "qty", "price"],
            ["Order ID", "Order Date", "Order-Status", "Customer ID", "Customer", "EMAIL", "City",
             "Product Code", "Product Name", "Product Category", "Quantity", "Unit Price"],
            ["№ заказа", "Дата", "Статус заказа", "ID клиента", "Клиент", "Почта", "Город",
             "Код товара", "Наименование", "Категория товара", "Кол-во", "Цена за единицу"],
        ],
    )  # fmt: skip
    def test_understands_headers_of_typical_exports(self, header: list[str]) -> None:
        assert map_columns(header) == {field: index for index, field in enumerate(FIELDS)}

    def test_every_header_name_belongs_to_one_field(self) -> None:
        names = [
            normalize_header(name) for column in COLUMNS for name in (column.field, *column.aliases)
        ]

        assert sorted(names) == sorted(set(names))

    def test_empty_header_is_missing_everything(self) -> None:
        with pytest.raises(InvalidHeaderError, match="order_number"):
            map_columns([])


class TestValueParsing:
    def test_valid_row(self) -> None:
        row = parsed()

        assert row.status is OrderStatus.DELIVERED
        assert row.ordered_at == datetime(2026, 1, 10, 10, 0, tzinfo=UTC)
        assert row.unit_price == Decimal("500")

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("2026-01-10T13:00:00+03:00", datetime(2026, 1, 10, 10, 0, tzinfo=UTC)),
            ("2026-01-10", datetime(2026, 1, 10, tzinfo=UTC)),
            ("10.01.2026", datetime(2026, 1, 10, tzinfo=UTC)),
            (" 1.2.2026 ", datetime(2026, 2, 1, tzinfo=UTC)),
            ("10.01.2026 10:05", datetime(2026, 1, 10, 10, 5, tzinfo=UTC)),
            ("10.01.2026 10:05:30", datetime(2026, 1, 10, 10, 5, 30, tzinfo=UTC)),
            (date(2026, 1, 10), datetime(2026, 1, 10, tzinfo=UTC)),
            (datetime(2026, 1, 10, 9, tzinfo=timezone(timedelta(hours=-1))),
             datetime(2026, 1, 10, 10, tzinfo=UTC)),
        ],
    )  # fmt: skip
    def test_datetime_formats(self, raw: object, expected: datetime) -> None:
        assert parsed(ordered_at=raw).ordered_at == expected

    @pytest.mark.parametrize(
        "raw", ["вчера", "31.02.2026", "15.01.26", "01/15/2026", "10.01.2026 25:00", 45000]
    )
    def test_rejects_unsupported_datetime(self, raw: object) -> None:
        assert set(errors(ordered_at=raw)) == {"ordered_at"}

    @pytest.mark.parametrize(
        "raw",
        [
            "1999-12-31T23:59:59",
            "2100-01-01",
            datetime(1900, 1, 1),
            # границы datetime: после перевода в UTC это год до н. э. и год 10000
            "0001-01-01T00:00:00+14:00",
            "9999-12-31T23:59:59-12:00",
            # по местному времени год допустимый, по UTC — уже нет
            "2000-01-01T00:00:00+03:00",
            "2099-12-31T23:00:00-03:00",
        ],
    )
    def test_rejects_datetime_out_of_range(self, raw: object) -> None:
        assert errors(ordered_at=raw) == {
            "ordered_at": ["Дата должна быть с 2000 по 2099 год (UTC)."]
        }

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("2000-01-01", datetime(2000, 1, 1, tzinfo=UTC)),
            ("2099-12-31T23:59:59", datetime(2099, 12, 31, 23, 59, 59, tzinfo=UTC)),
            ("1999-12-31T22:00:00-03:00", datetime(2000, 1, 1, 1, tzinfo=UTC)),
        ],
    )
    def test_accepts_datetime_on_range_bounds(self, raw: object, expected: datetime) -> None:
        ordered_at = parsed(ordered_at=raw).ordered_at

        assert ordered_at == expected
        assert ordered_at.tzinfo is UTC

    @pytest.mark.parametrize(
        ("raw", "expected"), [(3, 3), (3.0, 3), (2.9999999999999996, 3), ("3", 3), (" 3,0 ", 3)]
    )
    def test_quantity_accepts_integral_values(self, raw: object, expected: int) -> None:
        assert parsed(quantity=raw).quantity == expected

    @pytest.mark.parametrize("raw", [0, -1, 2.5, "abc", "2.5", True, float("inf")])
    def test_rejects_invalid_quantity(self, raw: object) -> None:
        assert set(errors(quantity=raw)) == {"quantity"}

    @pytest.mark.parametrize("raw", ["1e1000000", "-1e1000000", "0e1000000", "9" * 100_000, 1e308])
    def test_huge_quantity_is_rejected_without_computing_it(self, raw: object) -> None:
        started = time.perf_counter()

        assert errors(quantity=raw) == {"quantity": ["Не более 20 цифр."]}

        # int() от такого числа считается секунды и минуты, и лимит времени задачи его не прервёт
        assert time.perf_counter() - started < 0.5

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            (500.5, Decimal("500.5")),
            (33.35, Decimal("33.35")),
            # результат формулы: Excel хранит 17 цифр, а показывает и считает точными 15
            (0.30000000000000004, Decimal("0.3")),
            (59.970000000000006, Decimal("59.97")),
            (9999999999.99, Decimal("9999999999.99")),
            ("1 500,50", Decimal("1500.50")),
            ("1\xa0500.50", Decimal("1500.50")),
            ("1\u202f200,50 ₽", Decimal("1200.50")),
            ("1 200,50 руб.", Decimal("1200.50")),
            ("99 РУБ", Decimal("99")),
            ("99р.", Decimal("99")),
            (0, Decimal("0")),
        ],
    )
    def test_unit_price_formats(self, raw: object, expected: Decimal) -> None:
        assert parsed(unit_price=raw).unit_price == expected

    @pytest.mark.parametrize(
        "raw",
        [
            -0.01,
            "12.345",
            12.345,
            100 / 3,
            "abc",
            "NaN",
            float("nan"),
            10**11,
            False,
            "10 $",
            "₽",
            "руб",
        ],
    )
    def test_rejects_invalid_unit_price(self, raw: object) -> None:
        assert set(errors(unit_price=raw)) == {"unit_price"}

    def test_numeric_identifiers_lose_float_suffix(self) -> None:
        row = parsed(customer_id=1001.0, product_sku=12345, order_number=77.0)

        assert (row.customer_id, row.product_sku, row.order_number) == ("1001", "12345", "77")

    def test_status_is_case_insensitive(self) -> None:
        assert parsed(status=" Cancelled ").status is OrderStatus.CANCELLED

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("Новый", OrderStatus.NEW),
            ("оплачен", OrderStatus.PAID),
            (" Отправлен ", OrderStatus.SHIPPED),
            ("ДОСТАВЛЕН", OrderStatus.DELIVERED),
            ("Отменён", OrderStatus.CANCELLED),
            ("отменен", OrderStatus.CANCELLED),
        ],
    )
    def test_status_may_be_russian(self, raw: str, expected: OrderStatus) -> None:
        assert parsed(status=raw).status is expected

    def test_currency_is_not_accepted_in_quantity(self) -> None:
        assert set(errors(quantity="3 руб.")) == {"quantity"}

    def test_strings_are_stripped_and_optional_fields_default_to_empty(self) -> None:
        row = parsed(customer_name="  Анна  ", customer_email=None, customer_city="  ")

        assert (row.customer_name, row.customer_email, row.customer_city) == ("Анна", "", "")

    def test_rejects_invalid_email(self) -> None:
        assert set(errors(customer_email="not-an-email")) == {"customer_email"}

    def test_rejects_too_long_identifier(self) -> None:
        assert errors(product_sku="X" * 65) == {"product_sku": ["Не более 64 символов."]}


class TestErrorReporting:
    def test_blank_required_values_are_reported_as_missing(self) -> None:
        assert errors(product_sku=None, customer_name="   ") == {
            "customer_name": ["Обязательное поле."],
            "product_sku": ["Обязательное поле."],
        }

    def test_collects_errors_of_all_fields_in_russian(self) -> None:
        result = errors(quantity=0, unit_price="12.345", status="lost")

        assert result == {
            "status": ["Допустимые значения: new, paid, shipped, delivered, cancelled."],
            "quantity": ["Должно быть больше 0."],
            "unit_price": ["Не более 2 знаков после запятой."],
        }

    def test_short_rows_are_padded_with_blanks(self) -> None:
        parser = OrderRowParser(FIELDS)

        result = parser.parse(RawRow(number=7, values=("ORD-1",)))

        assert isinstance(result, RowError)
        assert result.row_number == 7
        assert "unit_price" in result.errors


def email_of_length(length: int) -> str:
    """Корректный по синтаксису email заданной длины (метки домена ≤ 63 символов)."""
    local = "a" * 64
    labels: list[str] = []
    remaining = length - len(local) - 1 - len(".com")
    while remaining > 0:
        label = min(remaining, 63)
        if remaining - label == 1:  # не оставлять «хвост» из одной точки
            label -= 1
        labels.append("b" * label)
        remaining -= label + 1
    email = f"{local}@{'.'.join(labels)}.com"
    assert len(email) == length, len(email)
    return email


class TestDatabaseLimits:
    """Схема пропускает ровно то, что помещается в колонки БД: иначе одна строка
    роняет весь импорт ошибкой БД вместо ошибки строки (замечания 1 и 2 ревью)."""

    @pytest.mark.parametrize(
        ("field", "max_length"),
        [
            ("order_number", 64),
            ("customer_id", 64),
            ("customer_name", 255),
            ("customer_city", 255),
            ("product_sku", 64),
            ("product_name", 255),
            ("category", 255),
        ],
    )
    def test_text_limits_match_database_columns(self, field: str, max_length: int) -> None:
        assert isinstance(parse(**{field: "x" * max_length}), OrderRow)
        assert set(errors(**{field: "x" * (max_length + 1)})) == {field}

    def test_email_limit_matches_database_column(self) -> None:
        assert parsed(customer_email=email_of_length(254)).customer_email
        assert set(errors(customer_email=email_of_length(255))) == {"customer_email"}

    def test_line_total_must_fit_database_column(self) -> None:
        assert parsed(quantity=1, unit_price="9999999999.99").unit_price == Decimal("9999999999.99")
        assert parsed(quantity=99, unit_price="9999999999.99")

        result = errors(quantity=20_000_000, unit_price=50_000)

        assert set(result) == {"unit_price"}
        assert "Сумма позиции" in result["unit_price"][0]


class TestRowErrorOrderNumber:
    """Номер заказа невалидной строки нужен, чтобы отклонить заказ целиком (ADR-0004)."""

    def test_is_kept_when_order_number_itself_is_valid(self) -> None:
        result = parse(quantity=0)

        assert isinstance(result, RowError)
        assert result.order_number == "ORD-1"

    def test_is_normalized_like_valid_values(self) -> None:
        result = parse(order_number=77.0, quantity=0)

        assert isinstance(result, RowError)
        assert result.order_number == "77"

    @pytest.mark.parametrize("order_number", [None, "   ", "X" * 65])
    def test_is_none_when_order_number_is_unusable(self, order_number: object) -> None:
        result = parse(order_number=order_number, quantity=0)

        assert isinstance(result, RowError)
        assert result.order_number is None
