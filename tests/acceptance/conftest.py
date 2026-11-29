"""Фикстуры приёмочных тестов: импорт файла через публичный API."""

from collections.abc import Callable
from typing import Any

import pytest
from rest_framework.test import APIClient

from tests.acceptance.client import build_xlsx, upload
from tests.acceptance.dataset import ROWS

ImportFile = Callable[..., dict[str, Any]]


@pytest.fixture
def import_file(api_client: APIClient) -> ImportFile:
    """Загружает файл и возвращает задачу импорта, прочитанную по ссылке из `Location`.

    Celery в тестах работает в eager-режиме, поэтому к моменту чтения задача уже обработана.
    """

    def _import(content: bytes, filename: str = "orders.xlsx") -> dict[str, Any]:
        response = upload(api_client, content, filename)
        assert response.status_code == 202, response.content
        job_response = api_client.get(response.headers["Location"])
        assert job_response.status_code == 200, job_response.content
        return dict(job_response.json())

    return _import


@pytest.fixture
def imported_dataset(import_file: ImportFile) -> dict[str, Any]:
    """Эталонный набор данных из dataset.py, успешно импортированный."""
    job = import_file(build_xlsx(ROWS))
    assert job["status"] == "completed", job
    return job
