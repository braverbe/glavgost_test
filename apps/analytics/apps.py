from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    """Сводные отчёты по продажам. Своих моделей нет — только selectors и API."""

    name = "apps.analytics"
    verbose_name = "Аналитика"
