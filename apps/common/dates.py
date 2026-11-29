"""Работа с периодами дат."""

from datetime import UTC, date, datetime, time, timedelta

from django.db.models import Q

INVERTED_RANGE_MESSAGE = "Дата окончания периода раньше даты начала."


def date_range_q(field: str, *, date_from: date | None, date_to: date | None) -> Q:
    """Фильтр по datetime-полю для периода дат, **обе границы включительно**.

    Границы превращаются в полуинтервал `[date_from 00:00, date_to + 1 день 00:00)` в UTC.
    В отличие от `field__date__gte`, такое условие не оборачивает колонку в функцию
    и может использовать индекс. `date_to = date.max` — то же, что отсутствие верхней границы.
    """
    condition = Q()
    if date_from is not None:
        condition &= Q(**{f"{field}__gte": datetime.combine(date_from, time.min, tzinfo=UTC)})
    if date_to is not None and date_to < date.max:
        next_day = date_to + timedelta(days=1)
        condition &= Q(**{f"{field}__lt": datetime.combine(next_day, time.min, tzinfo=UTC)})
    return condition
