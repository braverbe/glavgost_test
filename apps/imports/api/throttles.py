"""Ограничение частоты загрузок файлов."""

from django.conf import settings
from rest_framework.throttling import SimpleRateThrottle


class ImportUploadThrottle(SimpleRateThrottle):
    """Не больше `IMPORT_UPLOAD_RATE` загрузок с одного IP; пустое значение — без лимита.

    Лимит читается из настроек в момент запроса, а не при импорте модуля (как делает
    `ScopedRateThrottle`), поэтому его можно менять конфигурацией и в тестах.
    IP клиента определяется с учётом `NUM_PROXIES`: подделанный X-Forwarded-For без
    доверенного прокси не помогает обойти лимит.
    """

    scope = "import-uploads"

    def get_rate(self) -> str | None:
        return str(settings.IMPORT_UPLOAD_RATE) or None

    def get_cache_key(self, request, view):  # type: ignore[no-untyped-def]
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}
