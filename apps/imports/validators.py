"""Быстрые проверки загружаемого файла — до создания задачи (docs/import.md#проверки)."""

from pathlib import PurePath

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files import File

from apps.imports.exceptions import UnreadableFileError, UnsupportedFileFormatError
from apps.imports.readers import SUPPORTED_EXTENSIONS, get_reader

BYTES_IN_MEGABYTE = 1024 * 1024


def validate_import_file(file: File[bytes]) -> None:
    """Расширение, размер, сигнатура формата и размер после распаковки (защита от
    zip-бомб). Останавливается на первой проблеме.

    Файл целиком здесь не разбирается: открытие тяжёлой книги — работа воркера; размер
    после распаковки берётся из метаданных (центральный каталог ZIP) без чтения данных.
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
        raise _invalid_format(name)

    try:
        uncompressed_size = reader.uncompressed_size(file)  # type: ignore[arg-type]
    except UnreadableFileError:
        raise _invalid_format(name) from None
    max_uncompressed_mb = int(settings.IMPORT_MAX_UNCOMPRESSED_MB)
    if uncompressed_size > max_uncompressed_mb * BYTES_IN_MEGABYTE:
        raise ValidationError(
            "После распаковки файл больше %(max_uncompressed_mb)s МБ.",
            code="file_too_large",
            params={"max_uncompressed_mb": max_uncompressed_mb},
        )


def _invalid_format(name: str) -> ValidationError:
    return ValidationError(
        "Содержимое файла не соответствует формату %(extension)s.",
        code="invalid_file_format",
        params={"extension": PurePath(name).suffix.lower()},
    )
