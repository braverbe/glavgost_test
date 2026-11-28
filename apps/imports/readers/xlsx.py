"""Потоковое чтение .xlsx (ADR-0002)."""

import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from typing import BinaryIO, Final
from xml.etree.ElementTree import ParseError

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from apps.imports.exceptions import UnreadableFileError
from apps.imports.readers.base import RawRow, Table, is_blank

# Что бросает openpyxl на повреждённом или «не том» ZIP-файле.
_UNREADABLE_FILE_ERRORS = (
    InvalidFileException,
    zipfile.BadZipFile,
    KeyError,
    ValueError,
    ParseError,
    OSError,
)
_UNREADABLE_MESSAGE = "Файл не удалось прочитать как книгу Excel (.xlsx)."
#: Предел формата: строк с большим номером в настоящем .xlsx не бывает.
MAX_SHEET_ROWS: Final = 1_048_576


class XlsxReader:
    """Читает первый лист книги построчно, не загружая её в память целиком.

    `read_only=True` — потоковый разбор XML листа; `data_only=True` — значения формул,
    а не сами формулы. Полностью пустые строки пропускаются, но нумерация сохраняется.
    """

    signature = b"PK\x03\x04"  # XLSX — это ZIP-контейнер

    @contextmanager
    def open(self, file: BinaryIO) -> Iterator[Table]:
        try:
            workbook = load_workbook(file, read_only=True, data_only=True)
        except _UNREADABLE_FILE_ERRORS as exc:
            raise UnreadableFileError(_UNREADABLE_MESSAGE) from exc
        try:
            if not workbook.worksheets:
                raise UnreadableFileError(_UNREADABLE_MESSAGE)
            sheet = workbook.worksheets[0]
            # read_only-режим доверяет тегу <dimension> листа, а некоторые программы пишут
            # туда неверный диапазон (например, «A1») — данные молча обрезались бы.
            # Сброс заставляет читать лист до фактического конца.
            sheet.reset_dimensions()
            rows = _guarded(sheet.iter_rows(values_only=True))
            header = next(rows, ())
            yield Table(header=tuple(header), rows=_data_rows(rows))
        finally:
            workbook.close()

    def uncompressed_size(self, file: BinaryIO) -> int:
        """Сумма размеров файлов по центральному каталогу ZIP.

        Защищает от zip-бомб: `zipfile` не распаковывает больше объявленного размера
        (лишние данные дают ошибку CRC), поэтому проверки объявленного размера достаточно.
        """
        try:
            with zipfile.ZipFile(file) as archive:
                return sum(member.file_size for member in archive.infolist())
        except (zipfile.BadZipFile, OSError) as exc:
            raise UnreadableFileError(_UNREADABLE_MESSAGE) from exc
        finally:
            file.seek(0)


def _guarded(rows: Iterator[tuple[object, ...]]) -> Iterator[tuple[object, ...]]:
    """Переводит ошибки разбора посреди листа в ошибку уровня файла."""
    try:
        yield from rows
    except _UNREADABLE_FILE_ERRORS as exc:
        raise UnreadableFileError(_UNREADABLE_MESSAGE) from exc


def _data_rows(rows: Iterator[tuple[object, ...]]) -> Iterator[RawRow]:
    # openpyxl в read_only-режиме отдаёт и отсутствующие в XML строки (как пустые),
    # поэтому порядковый номер совпадает с номером строки в Excel. Обратная сторона: файл
    # на 5 КБ со строкой r="2000000000" дал бы миллиарды пустых строк — отсюда предел.
    for number, values in enumerate(rows, start=2):
        if number > MAX_SHEET_ROWS:
            raise UnreadableFileError(f"На листе больше {MAX_SHEET_ROWS} строк — предела .xlsx.")
        if all(is_blank(value) for value in values):
            continue
        yield RawRow(number=number, values=tuple(values))
