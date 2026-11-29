"""Общие поля сериализаторов API."""

from typing import Any

from rest_framework import serializers

from apps.common.money import DECIMAL_PLACES


def money_field(**kwargs: Any) -> serializers.DecimalField:
    """Деньги в ответе API: строка с двумя знаками после точки, без ограничения разрядов."""
    return serializers.DecimalField(max_digits=None, decimal_places=DECIMAL_PLACES, **kwargs)
