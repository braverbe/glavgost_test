"""Служебные эндпойнты."""

import logging

from django.db import DatabaseError, connection
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)


class HealthCheckView(APIView):
    """Проверка готовности сервиса: процесс жив и база данных отвечает.

    Используется healthcheck'ом docker-compose и может использоваться
    балансировщиком / оркестратором как readiness probe.
    """

    @extend_schema(
        responses={
            200: inline_serializer("HealthStatus", {"status": serializers.CharField()}),
            503: inline_serializer("HealthStatusUnavailable", {"status": serializers.CharField()}),
        },
        tags=["service"],
    )
    def get(self, request: Request) -> Response:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except DatabaseError:
            logger.exception("Health check failed: database is unavailable")
            return Response({"status": "unavailable"}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
        return Response({"status": "ok"})
