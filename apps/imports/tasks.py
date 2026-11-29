"""Celery-задачи импорта — тонкие обёртки над сервисным слоем (ADR-0001, ADR-0008)."""

import logging
from functools import partial
from typing import Any
from uuid import UUID

from celery import Task, shared_task
from django.conf import settings
from django.db import transaction
from kombu.exceptions import OperationalError

from apps.imports.models import ImportJob
from apps.imports.pipeline import run_import_job
from apps.imports.recovery import reassign_stale_jobs

logger = logging.getLogger(__name__)


@shared_task(
    name="imports.run_import_job",
    bind=True,
    # Подтверждение после выполнения + возврат в очередь, если процесс воркера погиб
    # (OOM, SIGKILL): без reject_on_worker_lost Celery подтвердил бы сообщение и задача
    # потерялась бы. Повторы безопасны (импорт идемпотентен) и ограничены счётчиком
    # попыток в ImportJob, поэтому «падающий» файл не зациклит очередь.
    acks_late=True,
    reject_on_worker_lost=True,
)
def run_import_job_task(self: Task[Any, Any], job_id: str) -> None:
    # id сообщения — токен: захватить задачу может только её текущее сообщение.
    task_id = UUID(self.request.id) if self.request.id else None
    run_import_job(UUID(job_id), task_id=task_id)


@shared_task(name="imports.recover_stale_jobs")
def recover_stale_jobs_task() -> None:
    """Периодически (Celery beat) ставит в очередь заново задачи, которые никто не обрабатывает."""
    for job in reassign_stale_jobs():
        send_import_job(job.job_id, job.task_id)


def send_import_job(job_id: UUID, task_id: UUID) -> None:
    """Отправляет сообщение с токеном задачи и лимитами времени.

    Недоступный брокер не роняет вызывающий код: ошибка пишется в лог, а задача
    остаётся `pending` — её поставит в очередь восстановление.
    """
    try:
        run_import_job_task.apply_async(
            args=(str(job_id),),
            task_id=str(task_id),
            soft_time_limit=settings.IMPORT_TASK_TIME_LIMIT_SECONDS,
            time_limit=settings.IMPORT_TASK_HARD_TIME_LIMIT_SECONDS,
        )
    except OperationalError:
        logger.exception("Could not enqueue import job %s; stale-job recovery will retry", job_id)


def enqueue_import_job(job: ImportJob) -> None:
    """Ставит задачу в очередь **после коммита** транзакции, создавшей `ImportJob`:
    иначе воркер может взять задачу раньше, чем запись станет видна в БД."""
    transaction.on_commit(partial(send_import_job, job.pk, job.task_id))
