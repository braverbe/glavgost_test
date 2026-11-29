"""Реестр ридеров по расширению файла. Новый формат = новый класс + строка в `READERS`."""

from collections.abc import Mapping
from pathlib import PurePath
from typing import Final

from apps.imports.exceptions import UnsupportedFileFormatError
from apps.imports.readers.base import RawRow, Table, TableReader
from apps.imports.readers.xlsx import XlsxReader

READERS: Final[Mapping[str, TableReader]] = {".xlsx": XlsxReader()}
SUPPORTED_EXTENSIONS: Final = frozenset(READERS)


def get_reader(file_name: str) -> TableReader:
    extension = PurePath(file_name).suffix.lower()
    try:
        return READERS[extension]
    except KeyError:
        raise UnsupportedFileFormatError(
            f"Формат «{extension or 'без расширения'}» не поддерживается. "
            f"Поддерживаются: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
        ) from None


__all__ = ["READERS", "SUPPORTED_EXTENSIONS", "RawRow", "Table", "TableReader", "get_reader"]
