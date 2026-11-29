"""Надёжность фоновой обработки (ADR-0008): постановка в очередь, токен сообщения,
восстановление зависших задач, лимит времени."""

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from kombu.exceptions import OperationalError
from pytest_django.fixtures import Settings
from rest_framework.test import APIClient

from apps.imports import pipeline, strategies, tasks
from apps.imports.models import ImportJob, ImportJobStatus
from apps.imports.recovery import reassign_stale_jobs
from apps.imports.services import create_import_job
from tests.acceptance import dataset
from tests.acceptance.client import build_xlsx

pytestmark = pytest.mark.django_db


def make_job() -> ImportJob:
    return create_import_job(file=ContentFile(build_xlsx(dataset.ORD_1)), file_name="orders.xlsx")


def age(job: ImportJob, **fields: Any) -> ImportJob:
    ImportJob.objects.filter(pk=job.pk).update(**fields)
    job.refresh_from_db()
    return job


# ======================================================================= enqueueing


class TestEnqueue:
    def test_upload_survives_unavailable_broker(
        self, django_capture_on_commit_callbacks: Callable[..., Any]
    ) -> None:
        file = SimpleUploadedFile("orders.xlsx", build_xlsx(dataset.ORD_1))

        with (
            patch.object(
                tasks.run_import_job_task, "apply_async", side_effect=OperationalError("down")
            ),
            django_capture_on_commit_callbacks(execute=True),
        ):
            response = APIClient().post("/api/v1/imports/", {"file": file}, format="multipart")

        assert response.status_code == 202
        assert ImportJob.objects.get().status == ImportJobStatus.PENDING

    def test_message_carries_job_token_and_time_limits(self, settings: Settings) -> None:
        settings.IMPORT_TASK_TIME_LIMIT_SECONDS = 600
        settings.IMPORT_TASK_HARD_TIME_LIMIT_SECONDS = 660
        job = make_job()

        with patch.object(tasks.run_import_job_task, "apply_async") as apply_async:
            tasks.send_import_job(job.pk, job.task_id)

        apply_async.assert_called_once_with(
            args=(str(job.pk),), task_id=str(job.task_id), soft_time_limit=600, time_limit=660
        )


# ==================================================================== fencing token


class TestFencingToken:
    def test_stale_message_is_ignored(self) -> None:
        job = make_job()

        assert pipeline.run_import_job(job.pk, task_id=uuid.uuid4()) is None

        job.refresh_from_db()
        assert job.status == ImportJobStatus.PENDING
        assert job.attempts == 0

    def test_current_message_processes_job(self) -> None:
        job = make_job()

        pipeline.run_import_job(job.pk, task_id=job.task_id)

        job.refresh_from_db()
        assert job.status == ImportJobStatus.COMPLETED

    def test_redelivered_message_restarts_interrupted_job_immediately(self) -> None:
        """После гибели воркера то же сообщение возвращается в очередь — без ожидания lease."""
        job = age(
            make_job(), status=ImportJobStatus.PROCESSING, started_at=timezone.now(), attempts=1
        )

        pipeline.run_import_job(job.pk, task_id=job.task_id)

        job.refresh_from_db()
        assert (job.status, job.attempts) == (ImportJobStatus.COMPLETED, 2)


# ========================================================================= recovery


class TestStaleJobRecovery:
    def test_requeues_pending_job_that_nobody_picked_up(self, settings: Settings) -> None:
        settings.IMPORT_STALE_PENDING_SECONDS = 900
        stale = age(make_job(), queued_at=timezone.now() - timedelta(minutes=16))
        fresh = make_job()
        old_token = stale.task_id

        requeued = reassign_stale_jobs()

        assert [(r.job_id, r.task_id) for r in requeued] == [
            (stale.pk, ImportJob.objects.get(pk=stale.pk).task_id)
        ]
        stale.refresh_from_db()
        assert stale.task_id != old_token
        assert stale.queued_at > timezone.now() - timedelta(minutes=1)
        assert ImportJob.objects.get(pk=fresh.pk).task_id == fresh.task_id

    def test_requeues_processing_job_only_after_lease(self, settings: Settings) -> None:
        settings.IMPORT_PROCESSING_LEASE_SECONDS = 3600
        now = timezone.now()
        abandoned = age(
            make_job(), status=ImportJobStatus.PROCESSING, started_at=now - timedelta(minutes=61)
        )
        alive = age(make_job(), status=ImportJobStatus.PROCESSING, started_at=now)

        requeued = reassign_stale_jobs()

        assert [r.job_id for r in requeued] == [abandoned.pk]
        assert ImportJob.objects.get(pk=alive.pk).task_id == alive.task_id

    @pytest.mark.parametrize("status", [ImportJobStatus.COMPLETED, ImportJobStatus.FAILED])
    def test_never_touches_finished_jobs(self, status: ImportJobStatus) -> None:
        long_ago = timezone.now() - timedelta(days=1)
        age(make_job(), status=status, queued_at=long_ago, started_at=long_ago)

        assert reassign_stale_jobs() == []

    def test_old_message_becomes_noop_after_requeue(self) -> None:
        job = age(make_job(), queued_at=timezone.now() - timedelta(days=1))
        old_token = job.task_id
        [requeued] = reassign_stale_jobs()

        assert pipeline.run_import_job(job.pk, task_id=old_token) is None
        pipeline.run_import_job(job.pk, task_id=requeued.task_id)

        job.refresh_from_db()
        assert (job.status, job.attempts) == (ImportJobStatus.COMPLETED, 1)

    def test_periodic_task_sends_requeued_jobs(self) -> None:
        job = age(make_job(), queued_at=timezone.now() - timedelta(days=1))

        with patch.object(tasks, "send_import_job") as send:
            tasks.recover_stale_jobs_task()

        job.refresh_from_db()
        send.assert_called_once_with(job.pk, job.task_id)


# ======================================================================= time limit


class TestTimeLimit:
    def test_soft_time_limit_fails_job_with_clear_message(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def too_slow(rows: Any) -> None:
            raise SoftTimeLimitExceeded

        monkeypatch.setattr(strategies, "write_order_rows", too_slow)
        job = make_job()

        pipeline.run_import_job(job.pk)

        job.refresh_from_db()
        assert job.status == ImportJobStatus.FAILED
        assert "лимит времени" in job.error_message


class TestConfiguration:
    def test_broker_does_not_redeliver_while_attempt_may_be_alive(self, settings: Settings) -> None:
        visibility = settings.CELERY_BROKER_TRANSPORT_OPTIONS["visibility_timeout"]

        assert visibility > settings.IMPORT_TASK_HARD_TIME_LIMIT_SECONDS
        assert visibility <= settings.IMPORT_PROCESSING_LEASE_SECONDS

    def test_recovery_is_scheduled(self, settings: Settings) -> None:
        tasks_scheduled = {entry["task"] for entry in settings.CELERY_BEAT_SCHEDULE.values()}

        assert "imports.recover_stale_jobs" in tasks_scheduled
