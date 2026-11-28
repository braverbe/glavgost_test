from django.apps import AppConfig


class CommonConfig(AppConfig):
    """Общая инфраструктура: healthcheck, базовые классы, общие утилиты API."""

    name = "apps.common"
