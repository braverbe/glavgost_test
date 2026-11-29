import resource
import sys
import time
from pathlib import Path
from typing import Any

from django.core.exceptions import ValidationError
from django.core.files import File
from django.core.management.base import BaseCommand, CommandError, CommandParser

from apps.imports.models import ImportJobStatus
from apps.imports.pipeline import run_import_job
from apps.imports.services import create_import_job
from apps.imports.validators import validate_import_file


class Command(BaseCommand):
    help = (
        "Импортирует файл заказов синхронно, без HTTP и Celery: та же задача ImportJob "
        "и тот же сервис, что и у API. Политика ошибок — из IMPORT_ERROR_POLICY."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("path", type=Path, help="Путь к .xlsx")

    def handle(self, *args: Any, **options: Any) -> None:
        path: Path = options["path"]
        if not path.is_file():
            raise CommandError(f"Файл не найден: {path}")

        with path.open("rb") as stream:
            file = File(stream, name=path.name)
            try:
                validate_import_file(file)
            except ValidationError as exc:
                raise CommandError(" ".join(exc.messages)) from exc
            job = create_import_job(file=file, file_name=path.name)

        self.stdout.write(f"Задача {job.pk}: импорт {path.name} ({job.error_policy})…")
        started = time.monotonic()
        run_import_job(job.pk)
        job.refresh_from_db()

        self.stdout.write(
            f"Статус: {job.status}; строк: {job.total_rows:,}, сохранено: {job.imported_rows:,}, "
            f"невалидных: {job.failed_rows:,}, пропущено (заказ с невалидной строкой): "
            f"{job.skipped_rows:,}; время: {time.monotonic() - started:.1f} с; "
            f"пиковая память процесса: {_peak_memory_mb():.0f} МБ"
        )
        if job.status == ImportJobStatus.FAILED:
            raise CommandError(job.error_message)
        self.stdout.write(self.style.SUCCESS("Импорт завершён."))


def _peak_memory_mb() -> float:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # Linux отдаёт килобайты, macOS — байты.
    return peak / 1024 / 1024 if sys.platform == "darwin" else peak / 1024
