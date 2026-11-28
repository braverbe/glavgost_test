"""Сценарии записи импорта: создание задачи и постановка её в очередь."""

from django.conf import settings
from django.core.files import File
from django.db import transaction

from apps.imports.enums import ImportErrorPolicy
from apps.imports.models import ImportJob
from apps.imports.tasks import enqueue_import_job


def create_import_job(*, file: File[bytes], file_name: str) -> ImportJob:
    """Сохраняет файл в Storage и создаёт задачу `pending`.

    Файл должен быть заранее проверен `validate_import_file`. Политика ошибок
    фиксируется в задаче из текущей конфигурации (ADR-0004).
    """
    job = ImportJob(
        original_file_name=file_name,
        error_policy=ImportErrorPolicy(settings.IMPORT_ERROR_POLICY),
    )
    job.file.save(file_name, file, save=False)
    job.save()
    return job


def submit_import_job(*, file: File[bytes], file_name: str) -> ImportJob:
    """Создаёт задачу и ставит её обработку в очередь Celery (сценарий HTTP API)."""
    with transaction.atomic():
        job = create_import_job(file=file, file_name=file_name)
        enqueue_import_job(job.pk)
    return job
