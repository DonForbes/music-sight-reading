from datetime import UTC, datetime

from sight_reading.models import Granularity, HistoryEntry
from sight_reading.summary import summarise


def entry(ts: datetime, answered: int, correct: int, time_ms: int, g: Granularity = Granularity.TEST) -> HistoryEntry:
    return HistoryEntry(
        period_start=ts, granularity=g, tests=1, questions_answered=answered, correct=correct, total_time_ms=time_ms
    )


def test_rolls_tests_up_into_days() -> None:
    history = [
        entry(datetime(2026, 1, 5, 9, tzinfo=UTC), 10, 8, 20_000),
        entry(datetime(2026, 1, 5, 18, tzinfo=UTC), 10, 6, 40_000),
        entry(datetime(2026, 1, 6, 9, tzinfo=UTC), 5, 5, 5_000),
    ]
    days = summarise(history)
    assert [(d.period_start.day, d.granularity, d.tests) for d in days] == [
        (5, Granularity.DAY, 2),
        (6, Granularity.DAY, 1),
    ]
    assert days[0].accuracy == 14 / 20
    assert days[0].average_time_ms == 3_000


def test_rolls_up_into_weeks_when_too_large() -> None:
    history = [entry(datetime(2026, 1, d, 9, tzinfo=UTC), 10, 5, 10_000) for d in range(5, 19)]
    weeks = summarise(history, weekly_threshold_bytes=1)
    # 5 Jan 2026 is a Monday, so the 14 days fall into exactly two weeks.
    assert [(w.period_start.day, w.granularity, w.tests) for w in weeks] == [
        (5, Granularity.WEEK, 7),
        (12, Granularity.WEEK, 7),
    ]


def test_existing_weeks_are_kept() -> None:
    history = [
        entry(datetime(2025, 12, 1, tzinfo=UTC), 70, 35, 70_000, Granularity.WEEK),
        entry(datetime(2026, 1, 5, 9, tzinfo=UTC), 10, 8, 20_000),
    ]
    assert [e.granularity for e in summarise(history)] == [Granularity.WEEK, Granularity.DAY]
