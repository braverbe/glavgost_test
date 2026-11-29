"""Помощники для работы с API «как внешний клиент»: только HTTP и файлы, без кода приложения."""

import io
import zipfile
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING, Any

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.test import APIClient

from tests.acceptance.dataset import HEADERS

if TYPE_CHECKING:
    # Тип ответа тестового клиента (с .json()) существует только в стабах DRF.
    from rest_framework.response import _MonkeyPatchedResponse as ApiResponse

API = "/api/v1"
IMPORTS_URL = f"{API}/imports/"
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_PAGE = {"page_size": 500}


def build_xlsx(
    rows: Iterable[Sequence[object]],
    headers: Sequence[str] | None = HEADERS,
) -> bytes:
    """Собирает .xlsx в памяти. `headers=None` — книга вообще без строк."""
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None
    if headers is not None:
        sheet.append(list(headers))
    for values in rows:
        sheet.append(list(values))
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def build_zip_that_is_not_xlsx() -> bytes:
    """Корректный ZIP (проходит проверку сигнатуры), но не книга Excel."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("hello.txt", "это не таблица")
    return buffer.getvalue()


def upload(client: APIClient, content: bytes, filename: str = "orders.xlsx") -> "ApiResponse":
    file = SimpleUploadedFile(filename, content, content_type=XLSX_CONTENT_TYPE)
    return client.post(IMPORTS_URL, {"file": file}, format="multipart")


def results(client: APIClient, url: str, **params: Any) -> list[dict[str, Any]]:
    """Все элементы пагинированного списка (наборы в тестах меньше одной страницы)."""
    response = client.get(url, {**MAX_PAGE, **params})
    assert response.status_code == 200, response.content
    body = response.json()
    assert body["count"] == len(body["results"]), "набор не поместился в одну страницу"
    return list(body["results"])


def id_by(client: APIClient, url: str, field: str, value: object) -> int:
    """id ресурса по значению поля (например, категории по имени)."""
    matches = [item for item in results(client, url) if item[field] == value]
    assert len(matches) == 1, f"{url}: ожидался один ресурс с {field}={value!r}, найдено {matches}"
    return int(matches[0]["id"])


def order_detail(client: APIClient, number: str) -> dict[str, Any]:
    order_id = id_by(client, f"{API}/orders/", "number", number)
    response = client.get(f"{API}/orders/{order_id}/")
    assert response.status_code == 200, response.content
    return dict(response.json())


def numbers(items: Iterable[dict[str, Any]]) -> list[str]:
    return [item["number"] for item in items]


def error_attrs(response: "ApiResponse") -> list[str | None]:
    body = response.json()
    assert body["type"] == "validation_error", body
    return [error["attr"] for error in body["errors"]]


def error_codes(response: "ApiResponse") -> list[str]:
    return [error["code"] for error in response.json()["errors"]]
