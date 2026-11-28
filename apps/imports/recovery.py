"""Восстановление задач импорта, которые никто не обрабатывает (ADR-0008).

Модуль только выбирает зависшие задачи и выдаёт им новый токен сообщения; отправку
сообщений делает периодическая Celery-задача (`tasks.recover_stale_jobs_task`).
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from apps.imports.models import ImportJob, ImportJobStatus

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RequeuedJob:
    job_id: uuid.UUID
    #: Новый токен: только сообщение с ним сможет захватить задачу.
    task_id: uuid.UUID


def reassign_stale_jobs(*, now: datetime | None = None) -> list[RequeuedJob]:
    """Выдаёт новый токен задачам, которые пора поставить в очередь заново.

    - `pending`, поставленные в очередь раньше `IMPORT_STALE_PENDING_SECONDS`: сообщение
      потеряно или не было отправлено (брокер был недоступен при загрузке);
    - `processing`, начатые раньше `IMPORT_PROCESSING_LEASE_SECONDS`: исходная попытка
      к этому моменту гарантированно остановлена жёстким лимитом времени.

    Токен меняется условным `UPDATE` по старому токену и статусу: если воркер успел
    захватить задачу или её уже переставили, задача пропускается. Старые сообщения
    после этого — no-op, поэтому двойной обработки не бывает.
    """
    now = now or timezone.now()
    stale = Q(
        status=ImportJobStatus.PENDING,
        queued_at__lt=now - timedelta(seconds=settings.IMPORT_STALE_PENDING_SECONDS),
    ) | Q(
        status=ImportJobStatus.PROCESSING,
        started_at__lt=now - timedelta(seconds=settings.IMPORT_PROCESSING_LEASE_SECONDS),
    )
    requeued: list[RequeuedJob] = []
    for job_id, status, task_id in ImportJob.objects.filter(stale).values_list(
        "pk", "status", "task_id"
    ):
        new_task_id = uuid.uuid4()
        reassigned = ImportJob.objects.filter(pk=job_id, status=status, task_id=task_id).update(
            task_id=new_task_id, queued_at=now
        )
        if reassigned:
            requeued.append(RequeuedJob(job_id=job_id, task_id=new_task_id))
    if requeued:
        logger.warning(
            "Requeued %s stale import job(s): %s",
            len(requeued),
            ", ".join(str(job.job_id) for job in requeued),
        )
    return requeued
