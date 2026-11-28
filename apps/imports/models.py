import uuid
from pathlib import PurePath

from django.db import models
from django.utils import timezone

from apps.imports.enums import ImportErrorPolicy

#: Django и так обрезает имя загруженного файла до 255 символов (с сохранением расширения).
FILE_NAME_MAX_LENGTH = 255


class ImportJobStatus(models.TextChoices):
    PENDING = "pending", "В очереди"
    PROCESSING = "processing", "Обрабатывается"
    COMPLETED = "completed", "Завершён"
    FAILED = "failed", "Ошибка"


def import_file_path(instance: "ImportJob", filename: str) -> str:
    """Путь в Storage не зависит от имени, присланного клиентом (оно хранится отдельно)."""
    extension = PurePath(filename).suffix.lower()
    return f"imports/{timezone.now():%Y/%m/%d}/{instance.pk}{extension}"


class ImportJob(models.Model):
    """Задача импорта одного файла.

    `id` — UUID: публичный идентификатор, который нельзя перебрать.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file = models.FileField("файл", upload_to=import_file_path, max_length=255)
    original_file_name = models.CharField("имя загруженного файла", max_length=FILE_NAME_MAX_LENGTH)
    status = models.CharField(
        "статус",
        max_length=16,
        choices=ImportJobStatus.choices,
        default=ImportJobStatus.PENDING,
    )
    error_policy = models.CharField(
        "политика ошибок",
        max_length=32,
        choices=[(policy.value, policy.value) for policy in ImportErrorPolicy],
        help_text="Фиксируется при создании задачи (ADR-0004).",
    )
    total_rows = models.PositiveIntegerField("строк в файле", default=0)
    imported_rows = models.PositiveIntegerField("сохранено строк", default=0)
    failed_rows = models.PositiveIntegerField("невалидных строк", default=0)
    skipped_rows = models.PositiveIntegerField(
        "пропущено строк",
        default=0,
        help_text="Валидные строки заказов, отклонённых из-за невалидной строки (ADR-0004).",
    )
    error_message = models.TextField("причина ошибки", blank=True)
    task_id = models.UUIDField(
        "токен сообщения очереди",
        default=uuid.uuid4,
        editable=False,
        help_text="id текущего сообщения Celery: устаревшие сообщения не захватывают задачу.",
    )
    queued_at = models.DateTimeField(
        "поставлена в очередь",
        default=timezone.now,
        help_text="Последняя постановка в очередь: по ней восстанавливаются зависшие задачи.",
    )
    attempts = models.PositiveSmallIntegerField(
        "попыток обработки",
        default=0,
        help_text="Растёт при каждой доставке задачи воркеру; ограничивает повторы после сбоев.",
    )
    created_at = models.DateTimeField("создана", auto_now_add=True, db_index=True)
    started_at = models.DateTimeField("начата", null=True, blank=True)
    finished_at = models.DateTimeField("завершена", null=True, blank=True)

    class Meta:
        verbose_name = "задача импорта"
        verbose_name_plural = "задачи импорта"

    def __str__(self) -> str:
        return f"{self.original_file_name} ({self.get_status_display()})"


class ImportRowError(models.Model):
    """Ошибки одной строки файла: `{"<поле>": ["сообщение", ...]}`."""

    job = models.ForeignKey(
        ImportJob, verbose_name="задача", on_delete=models.CASCADE, related_name="row_errors"
    )
    row_number = models.PositiveIntegerField("номер строки")
    errors = models.JSONField("ошибки по полям")

    class Meta:
        verbose_name = "ошибка строки"
        verbose_name_plural = "ошибки строк"
        constraints = (
            models.UniqueConstraint(
                fields=["job", "row_number"], name="imports_importrowerror_unique_row_per_job"
            ),
        )

    def __str__(self) -> str:
        return f"{self.job_id}: строка {self.row_number}"
