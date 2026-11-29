"""Пагинация API."""

from django.conf import settings
from rest_framework.pagination import PageNumberPagination


class DefaultPageNumberPagination(PageNumberPagination):
    """`?page=N&page_size=M`; размеры страниц берутся из настроек в момент запроса.

    Значения читаются свойствами, а не атрибутами класса, чтобы изменение настроек
    (в том числе `override_settings` в тестах) применялось без перезапуска.
    """

    page_size_query_param = "page_size"

    @property
    def page_size(self) -> int:  # type: ignore[override]
        return int(settings.API_PAGE_SIZE)

    @property
    def max_page_size(self) -> int:  # type: ignore[override]
        return int(settings.API_MAX_PAGE_SIZE)
