"""Тесты служебного эндпойнта /health/."""

from typing import Any
from unittest.mock import patch

import pytest
from django.db import DatabaseError
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


def test_health_returns_ok_when_database_is_available(api_client: APIClient) -> None:
    response = api_client.get(reverse("common:health"))

    assert response.status_code == status.HTTP_200_OK
    assert response.json() == {"status": "ok"}


def test_health_returns_503_when_database_is_unavailable(api_client: APIClient) -> None:
    with patch("apps.common.views.connection.cursor", side_effect=DatabaseError):
        response = api_client.get(reverse("common:health"))

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert response.json() == {"status": "unavailable"}


def test_openapi_schema_is_generated(api_client: APIClient) -> None:
    response = api_client.get(reverse("schema"))

    assert response.status_code == status.HTTP_200_OK


def test_health_is_exempt_from_https_redirect(settings: Any) -> None:
    """Healthcheck контейнера ходит по HTTP изнутри: редирект на HTTPS сломал бы его."""
    settings.SECURE_SSL_REDIRECT = True
    client = APIClient()

    assert client.get(reverse("common:health")).status_code == status.HTTP_200_OK
    assert client.get("/api/v1/orders/").status_code == status.HTTP_301_MOVED_PERMANENTLY
