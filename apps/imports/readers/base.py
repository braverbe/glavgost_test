"""Контракт ридера табличных файлов: только «сырые» строки, без знания о заказах."""

from collections.abc import Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import BinaryIO, Protocol


@dataclass(frozen=True, slots=True)
class RawRow:
    """Строка данных: номер — как его видит пользователь в Excel (заголовок — строка 1)."""

    number: int
    values: tuple[object, ...]


@dataclass(frozen=True, slots=True)
class Table:
    """Открытая таблица: заголовок и ленивый итератор непустых строк данных."""

    header: tuple[object, ...]
    rows: Iterator[RawRow]


class TableReader(Protocol):
    """Strategy для формата файла. Реализации регистрируются в `readers.READERS`."""

    #: Начало содержимого файла: дешёвая проверка формата при загрузке.
    signature: bytes

    def open(self, file: BinaryIO) -> AbstractContextManager[Table]:
        """Открывает файл и отдаёт таблицу; ресурсы освобождаются на выходе из контекста."""
        ...

    def uncompressed_size(self, file: BinaryIO) -> int:
        """Объём данных после распаковки по метаданным файла — дёшево, без чтения данных.

        Бросает `UnreadableFileError`, если метаданные не читаются.
        """
        ...


def is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())
