"""Защита загрузки (docs/import.md#проверки): лимит частоты и размер после распаковки."""

import io
import zipfile
from collections.abc import Iterator

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from pytest_django.fixtures import Settings
from rest_framework.test import APIClient

from tests.acceptance import dataset
from tests.acceptance.client import build_xlsx

pytestmark = pytest.mark.django_db

IMPORTS_URL = "/api/v1/imports/"


def upload(client: APIClient, content: bytes, *, forwarded_for: str | None = None) -> int:
    file = SimpleUploadedFile("orders.xlsx", content)
    headers = {"X-Forwarded-For": forwarded_for} if forwarded_for else {}
    response = client.post(IMPORTS_URL, {"file": file}, format="multipart", headers=headers)
    return int(response.status_code)


def zip_with_member(size: int) -> bytes:
    """ZIP с одним файлом из нулей заданного размера: сжимается в сотни раз."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/worksheets/sheet1.xml", b"0" * size)
    return buffer.getvalue()


class TestUploadRateLimit:
    @pytest.fixture(autouse=True)
    def _clean_counters(self) -> Iterator[None]:
        cache.clear()
        yield
        cache.clear()

    def test_rejects_uploads_above_the_rate(self, settings: Settings) -> None:
        settings.IMPORT_UPLOAD_RATE = "2/minute"
        client = APIClient()
        content = build_xlsx(dataset.ORD_1)

        statuses = [upload(client, content) for _ in range(3)]

        assert statuses == [202, 202, 429]
        response = client.post(IMPORTS_URL, {}, format="multipart")
        body = response.json()
        assert (body["type"], body["errors"][0]["code"]) == ("client_error", "throttled")
        assert "Retry-After" in response.headers

    def test_reading_endpoints_are_not_limited(self, settings: Settings) -> None:
        settings.IMPORT_UPLOAD_RATE = "1/minute"
        client = APIClient()

        assert [client.get(IMPORTS_URL).status_code for _ in range(3)] == [200, 200, 200]

    def test_forged_forwarded_for_does_not_bypass_the_rate(self, settings: Settings) -> None:
        """Без доверенных прокси (API_NUM_PROXIES=0) клиент определяется по REMOTE_ADDR."""
        settings.IMPORT_UPLOAD_RATE = "1/minute"
        client = APIClient()
        content = build_xlsx(dataset.ORD_1)

        first = upload(client, content, forwarded_for="10.0.0.1")
        second = upload(client, content, forwarded_for="10.0.0.2")

        assert (first, second) == (202, 429)

    def test_empty_rate_disables_the_limit(self, settings: Settings) -> None:
        settings.IMPORT_UPLOAD_RATE = ""
        client = APIClient()
        content = build_xlsx(dataset.ORD_1)

        assert {upload(client, content) for _ in range(5)} == {202}


class TestUncompressedSize:
    def test_rejects_archive_that_unpacks_beyond_the_limit(self, settings: Settings) -> None:
        settings.IMPORT_MAX_UNCOMPRESSED_MB = 1
        bomb = zip_with_member(2 * 1024 * 1024)
        assert len(bomb) < 100 * 1024  # сам файл маленький — проверка по размеру его не ловит

        response = APIClient().post(
            IMPORTS_URL,
            {"file": SimpleUploadedFile("orders.xlsx", bomb)},
            format="multipart",
        )

        assert response.status_code == 400
        assert [(e["attr"], e["code"]) for e in response.json()["errors"]] == [
            ("file", "file_too_large")
        ]

    def test_accepts_archive_within_the_limit(self, settings: Settings) -> None:
        settings.IMPORT_MAX_UNCOMPRESSED_MB = 1

        assert upload(APIClient(), zip_with_member(512 * 1024)) == 202

    def test_rejects_zip_signature_without_readable_directory(self) -> None:
        response = APIClient().post(
            IMPORTS_URL,
            {"file": SimpleUploadedFile("orders.xlsx", b"PK\x03\x04" + b"garbage" * 100)},
            format="multipart",
        )

        assert response.status_code == 400
        assert [(e["attr"], e["code"]) for e in response.json()["errors"]] == [
            ("file", "invalid_file_format")
        ]
