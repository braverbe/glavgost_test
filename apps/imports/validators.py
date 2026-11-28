"""Быстрые проверки загружаемого файла — до создания задачи (docs/import.md#проверки)."""

from pathlib import PurePath

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files import File

from apps.imports.exceptions import UnsupportedFileFormatError
from apps.imports.readers import SUPPORTED_EXTENSIONS, get_reader

BYTES_IN_MEGABYTE = 1024 * 1024


def validate_import_file(file: File[bytes]) -> None:
    """Расширение, размер и сигнатура формата. Останавливается на первой проблеме.

    Файл целиком здесь не разбирается: открытие тяжёлой книги — работа воркера.
    """
    name = PurePath(file.name or "").name
    try:
        reader = get_reader(name)
    except UnsupportedFileFormatError:
        raise ValidationError(
            "Неподдерживаемый формат файла. Допустимые расширения: %(extensions)s.",
            code="invalid_extension",
            params={"extensions": ", ".join(sorted(SUPPORTED_EXTENSIONS))},
        ) from None

    max_size_mb = int(settings.IMPORT_MAX_FILE_SIZE_MB)
    if file.size is not None and file.size > max_size_mb * BYTES_IN_MEGABYTE:
        raise ValidationError(
            "Файл больше %(max_size_mb)s МБ.",
            code="file_too_large",
            params={"max_size_mb": max_size_mb},
        )

    file.seek(0)
    signature = file.read(len(reader.signature))
    file.seek(0)
    if signature != reader.signature:
        raise ValidationError(
            "Содержимое файла не соответствует формату %(extension)s.",
            code="invalid_file_format",
            params={"extension": PurePath(name).suffix.lower()},
        )
