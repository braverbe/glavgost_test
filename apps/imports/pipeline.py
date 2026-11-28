"""Выполнение задачи импорта: захват задачи, выбор политики, фиксация результата.

Единая точка входа для Celery-задачи и management-команды.
"""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from uuid import UUID

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from apps.imports.enums import ImportErrorPolicy
from apps.imports.exceptions import ImportFileError
from apps.imports.models import ImportJob, ImportJobStatus, ImportRowError
from apps.imports.readers import Table, get_reader
from apps.imports.strategies import STRATEGIES, ImportCounters, ImportOutcome, ImportStrategy

logger = logging.getLogger(__name__)

UNEXPECTED_ERROR_MESSAGE = (
    "Непредвиденная ошибка при обработке файла. Подробности — в логах сервиса."
)
#: Сколько раз задачу можно начать заново после прерванной обработки (гибель воркера).
MAX_PROCESSING_ATTEMPTS = 3
TOO_MANY_ATTEMPTS_MESSAGE = (
    "Обработка прервалась {attempts} раза подряд (например, процесс воркера был остановлен "
    "из-за нехватки памяти). Задача остановлена, чтобы не повторяться бесконечно."
)
_CLAIMABLE_STATUSES = (ImportJobStatus.PENDING, ImportJobStatus.PROCESSING)


def run_import_job(job_id: UUID) -> ImportJob | None:
    """Обрабатывает задачу. Возвращает `None`, если задача уже завершена (повторная доставка).

    Не бросает исключений из-за содержимого файла: любая ошибка фиксируется в задаче
    как `failed`, чтобы клиент увидел причину, а не «вечный» `processing`.
    """
    job = _claim(job_id)
    if job is None:
        logger.info("Import job %s is already finished, skipping", job_id)
        return None
    if job.attempts > MAX_PROCESSING_ATTEMPTS:
        interrupted = job.attempts - 1
        logger.error("Import job %s gave up after %s interrupted attempts", job_id, interrupted)
        message = TOO_MANY_ATTEMPTS_MESSAGE.format(attempts=interrupted)
        _finish(job, ImportOutcome(ImportCounters(), error_message=message))
        return job

    strategy = _build_strategy(job)
    started = time.monotonic()
    try:
        outcome = strategy.run()
    except ImportFileError as exc:
        outcome = ImportOutcome(strategy.counters, error_message=str(exc))
    except Exception:
        logger.exception("Import job %s crashed", job_id)
        outcome = ImportOutcome(strategy.counters, error_message=UNEXPECTED_ERROR_MESSAGE)

    _finish(job, outcome)
    logger.info(
        "Import job %s finished: status=%s total=%s imported=%s failed=%s skipped=%s in %.1fs",
        job_id,
        job.status,
        job.total_rows,
        job.imported_rows,
        job.failed_rows,
        job.skipped_rows,
        time.monotonic() - started,
    )
    return job


def _claim(job_id: UUID) -> ImportJob | None:
    """Переводит задачу в `processing` и сбрасывает результаты прошлой попытки.

    `processing` тоже можно захватить: это прерванная попытка (погиб процесс воркера,
    брокер вернул задачу в очередь) — импорт идемпотентен, поэтому её безопасно начать
    заново. Каждый захват увеличивает `attempts`.
    """
    claimed = ImportJob.objects.filter(pk=job_id, status__in=_CLAIMABLE_STATUSES).update(
        status=ImportJobStatus.PROCESSING,
        started_at=timezone.now(),
        finished_at=None,
        error_message="",
        attempts=F("attempts") + 1,
        **asdict(ImportCounters()),
    )
    if not claimed:
        return None
    ImportRowError.objects.filter(job_id=job_id).delete()
    return ImportJob.objects.get(pk=job_id)


def _build_strategy(job: ImportJob) -> ImportStrategy:
    strategy_class = STRATEGIES[ImportErrorPolicy(job.error_policy)]

    @contextmanager
    def open_table() -> Iterator[Table]:
        reader = get_reader(job.file.name)
        with job.file.open("rb") as file, reader.open(file) as table:
            yield table

    return strategy_class(
        job=job,
        open_table=open_table,
        chunk_size=settings.IMPORT_CHUNK_SIZE,
        max_stored_errors=settings.IMPORT_MAX_STORED_ERRORS,
    )


def _finish(job: ImportJob, outcome: ImportOutcome) -> None:
    job.status = ImportJobStatus.COMPLETED if outcome.succeeded else ImportJobStatus.FAILED
    job.error_message = outcome.error_message
    job.finished_at = timezone.now()
    for field, value in asdict(outcome.counters).items():
        setattr(job, field, value)
    job.save(
        update_fields=[
            "status",
            "error_message",
            "finished_at",
            "total_rows",
            "imported_rows",
            "failed_rows",
            "skipped_rows",
        ]
    )
