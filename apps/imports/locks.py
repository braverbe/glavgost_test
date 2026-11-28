"""Согласование записи параллельных импортов (ADR-0003, замечание ревью о deadlock).

Внутри одной транзакции чанка ключи upsert'ов отсортированы, а таблицы идут в фиксированном
порядке, поэтому транзакции чанков `skip_invalid_rows` берут row-level блокировки в едином
глобальном порядке и не могут взаимно заблокироваться — им достаточно **разделяемой**
блокировки.

Транзакция записи `abort_on_error` охватывает все чанки файла: после строк второго чанка
она снова берёт блокировки «в начале» порядка, и глобальный порядок нарушается. Поэтому
она берёт **эксклюзивную** блокировку и на время записи исключает другие импорты.

Блокировки — транзакционные advisory-блокировки PostgreSQL: снимаются сами при commit
или rollback, не мешают чтению данных и не требуют отдельной таблицы.
"""

from typing import Final

from django.db import connection

#: Ключ advisory-блокировки записи импорта: произвольная, но постоянная константа проекта.
IMPORT_WRITE_LOCK_ID: Final = 0x0_1A_B0_0D

_ACQUIRE_SQL: Final = {
    True: "SELECT pg_advisory_xact_lock(%s)",
    False: "SELECT pg_advisory_xact_lock_shared(%s)",
}


def lock_import_writes(*, exclusive: bool) -> None:
    """Берёт блокировку записи импорта до конца текущей транзакции (ждёт, если занята).

    Вызывается внутри `transaction.atomic()`: вне транзакции блокировка снялась бы сразу.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("Блокировку записи импорта можно взять только внутри транзакции.")
    with connection.cursor() as cursor:
        cursor.execute(_ACQUIRE_SQL[exclusive], [IMPORT_WRITE_LOCK_ID])
