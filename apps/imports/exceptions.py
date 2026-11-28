"""Ошибки уровня файла: импорт невозможен целиком. Текст ошибки показывается пользователю."""


class ImportFileError(Exception):
    """Базовая ошибка уровня файла."""


class UnsupportedFileFormatError(ImportFileError):
    """Для расширения файла нет ридера."""


class UnreadableFileError(ImportFileError):
    """Файл повреждён или не является таблицей ожидаемого формата."""


class InvalidHeaderError(ImportFileError):
    """Заголовки не позволяют сопоставить колонки с полями."""
