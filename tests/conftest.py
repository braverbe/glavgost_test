"""Общие фикстуры для всех уровней тестов."""

from pathlib import Path

import pytest
from pytest_django.fixtures import Settings
from rest_framework.test import APIClient


@pytest.fixture(autouse=True)
def _isolated_media_root(settings: Settings, tmp_path: Path) -> None:
    """Каждый тест пишет загружаемые файлы во временный каталог, а не в общий MEDIA_ROOT."""
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def api_client() -> APIClient:
    return APIClient()
