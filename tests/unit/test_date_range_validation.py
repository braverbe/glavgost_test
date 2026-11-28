"""Границы периода `date_from` / `date_to` — одинаковое поведение во всех эндпойнтах."""

import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

REPORT_URLS = [
    "/api/v1/orders/",
    "/api/v1/analytics/summary/",
    "/api/v1/analytics/top-products/",
    "/api/v1/analytics/categories/",
    "/api/v1/analytics/revenue-by-period/",
]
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


@pytest.mark.parametrize("url", REPORT_URLS)
def test_extreme_dates_are_valid_bounds(url: str) -> None:
    response = APIClient().get(url, {"date_from": "0001-01-01", "date_to": "9999-12-31"})

    assert response.status_code == 200
