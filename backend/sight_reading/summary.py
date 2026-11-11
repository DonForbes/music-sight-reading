"""History roll-ups applied when the workflow continues-as-new."""

import json
from collections.abc import Callable
from datetime import datetime, timedelta

from .models import Granularity, HistoryEntry, HistoryPoint

# Workflow payloads are capped at 2 MB; roll up to weeks well before that.
WEEKLY_THRESHOLD_BYTES = 1_500_000


def _day_start(ts: datetime) -> datetime:
    return ts.replace(hour=0, minute=0, second=0, microsecond=0)


def _week_start(ts: datetime) -> datetime:
    return _day_start(ts) - timedelta(days=ts.weekday())


def _roll_up(
    entries: list[HistoryEntry], granularity: Granularity, bucket: Callable[[datetime], datetime]
) -> list[HistoryEntry]:
    buckets: dict[datetime, HistoryEntry] = {}
    for entry in entries:
        key = bucket(entry.period_start)
        current = buckets.get(key)
        if current is None:
            buckets[key] = entry.model_copy(update={"period_start": key, "granularity": granularity})
        else:
            current.tests += entry.tests
            current.questions_answered += entry.questions_answered
            current.correct += entry.correct
            current.total_time_ms += entry.total_time_ms
    return sorted(buckets.values(), key=lambda e: e.period_start)


def history_size_bytes(entries: list[HistoryEntry]) -> int:
    return len(json.dumps([e.model_dump(mode="json") for e in entries]))


def summarise(
    entries: list[HistoryEntry], weekly_threshold_bytes: int = WEEKLY_THRESHOLD_BYTES
) -> list[HistoryEntry]:
    """Roll individual tests up into days; roll everything up into weeks if still too big.

    Entries already summarised at a coarser granularity keep that granularity.
    """
    weeks = [e for e in entries if e.granularity == Granularity.WEEK]
    finer = [e for e in entries if e.granularity != Granularity.WEEK]
    summarised = weeks + _roll_up(finer, Granularity.DAY, _day_start)
    if history_size_bytes(summarised) >= weekly_threshold_bytes:
        summarised = _roll_up(summarised, Granularity.WEEK, _week_start)
    return sorted(summarised, key=lambda e: e.period_start)


def to_points(entries: list[HistoryEntry]) -> list[HistoryPoint]:
    return [
        HistoryPoint(
            period_start=e.period_start,
            granularity=e.granularity,
            tests=e.tests,
            questions_answered=e.questions_answered,
            accuracy=e.accuracy,
            average_time_ms=e.average_time_ms,
        )
        for e in entries
    ]
