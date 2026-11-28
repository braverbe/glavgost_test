"""Celery-задачи импорта — тонкие обёртки над `pipeline`."""

from functools import partial
from uuid import UUID

from celery import shared_task
from django.db import transaction

from apps.imports.pipeline import run_import_job


@shared_task(
    name="imports.run_import_job",
    # Подтверждение после выполнения + возврат в очередь, если процесс воркера погиб
    # (OOM, SIGKILL): без reject_on_worker_lost Celery подтвердил бы сообщение и задача
    # потерялась бы. Повторы безопасны (импорт идемпотентен) и ограничены счётчиком
    # попыток в ImportJob, поэтому «падающий» файл не зациклит очередь.
    acks_late=True,
    reject_on_worker_lost=True,
)
def run_import_job_task(job_id: str) -> None:
    run_import_job(UUID(job_id))


def enqueue_import_job(job_id: UUID) -> None:
    """Ставит задачу в очередь **после коммита** транзакции, создавшей `ImportJob`:
    иначе воркер может взять задачу раньше, чем запись станет видна в БД."""
    transaction.on_commit(partial(run_import_job_task.delay, str(job_id)))
