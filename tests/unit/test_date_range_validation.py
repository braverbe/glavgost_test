"""Перевёрнутый период (`date_from > date_to`) — одинаковая ошибка во всех эндпойнтах."""

import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

INVERTED = {"date_from": "2026-02-01", "date_to": "2026-01-01"}


@pytest.mark.parametrize(
    "url",
    ["/api/v1/orders/", "/api/v1/analytics/summary/", "/api/v1/analytics/revenue-by-period/"],
)
def test_inverted_range_is_rejected_on_date_to(url: str) -> None:
    response = APIClient().get(url, INVERTED)

    assert response.status_code == 400
    body = response.json()
    assert body["type"] == "validation_error"
    assert [error["attr"] for error in body["errors"]] == ["date_to"]


def test_same_day_range_is_valid() -> None:
    response = APIClient().get(
        "/api/v1/orders/", {"date_from": "2026-01-01", "date_to": "2026-01-01"}
    )

    assert response.status_code == 200
