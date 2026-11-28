"""Сценарии чтения импорта."""

from uuid import UUID

from django.db.models import QuerySet

from apps.imports.models import ImportJob, ImportRowError


def import_job_list() -> QuerySet[ImportJob]:
    return ImportJob.objects.order_by("-created_at")


def row_error_list(*, job_id: UUID) -> QuerySet[ImportRowError]:
    return ImportRowError.objects.filter(job_id=job_id).order_by("row_number")
