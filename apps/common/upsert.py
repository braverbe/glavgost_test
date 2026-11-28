"""Массовый upsert по естественному ключу (PostgreSQL `INSERT … ON CONFLICT DO UPDATE`)."""

from collections.abc import Iterable, Sequence
from operator import attrgetter
from typing import Any

from django.db import models

UPSERT_BATCH_SIZE = 1000


def bulk_upsert[M: models.Model](
    model: type[M],
    objects: Iterable[M],
    *,
    unique_fields: Sequence[str],
    update_fields: Sequence[str],
) -> list[M]:
    """Вставляет новые и обновляет существующие строки, возвращает объекты с `pk`.

    - Дубликаты по ключу схлопываются, **побеждает последний** объект: PostgreSQL не позволяет
      одному `ON CONFLICT DO UPDATE` обновить строку дважды.
    - Объекты сортируются по ключу: параллельные транзакции берут row-level блокировки
      в одном порядке, что исключает взаимоблокировки (ADR-0003).
    - На PostgreSQL Django проставляет `pk` и для вставленных, и для обновлённых строк
      (`RETURNING`), поэтому отдельный запрос за id не нужен.
    """
    key_attnames = [model._meta.get_field(name).attname for name in unique_fields]  # type: ignore[union-attr]
    key_of = attrgetter(*key_attnames)
    latest: dict[Any, M] = {key_of(obj): obj for obj in objects}
    if not latest:
        return []
    ordered = [latest[key] for key in sorted(latest)]
    return model._default_manager.bulk_create(
        ordered,
        batch_size=UPSERT_BATCH_SIZE,
        update_conflicts=True,
        unique_fields=unique_fields,
        update_fields=update_fields,
    )
