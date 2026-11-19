from datetime import UTC, date, datetime

from sight_reading.models import Granularity, HistoryEntry, PracticeSummary
from sight_reading.summary import record_test, summarise, summary_from_history, summary_view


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


def test_streak_counts_consecutive_local_days() -> None:
    summary = PracticeSummary()
    # 23:30 UTC on 5 Jan is still 5 Jan in New York, but 1 a.m. on the 6th UTC is 8 p.m. on the 5th.
    record_test(summary, datetime(2026, 1, 5, 23, 30, tzinfo=UTC), -300, 10, 8, 20_000)
    record_test(summary, datetime(2026, 1, 6, 1, tzinfo=UTC), -300, 10, 6, 40_000)
    assert (summary.current_streak, summary.max_streak, summary.last_played_on) == (1, 1, date(2026, 1, 5))
    record_test(summary, datetime(2026, 1, 6, 20, tzinfo=UTC), -300, 5, 5, 5_000)
    record_test(summary, datetime(2026, 1, 7, 20, tzinfo=UTC), -300, 5, 5, 5_000)
    assert (summary.current_streak, summary.max_streak) == (3, 3)
    assert (summary.tests, summary.questions_answered, summary.correct, summary.total_time_ms) == (4, 30, 24, 70_000)

    # Missing the 8th restarts the streak, but the best one is kept.
    record_test(summary, datetime(2026, 1, 9, 20, tzinfo=UTC), -300, 5, 5, 5_000)
    assert (summary.current_streak, summary.max_streak) == (1, 3)


def test_view_drops_the_streak_after_a_missed_day() -> None:
    summary = PracticeSummary(
        tests=2, questions_answered=20, correct=15, total_time_ms=40_000,
        current_streak=4, max_streak=6, last_played_on=date(2026, 1, 5), utc_offset_minutes=60,
    )
    view = summary_view(summary, datetime(2026, 1, 6, 22, 59, tzinfo=UTC))  # 23:59 on the 6th locally
    assert (view.accuracy, view.average_time_ms, view.current_streak, view.max_streak) == (0.75, 2_000, 4, 6)
    assert summary_view(summary, datetime(2026, 1, 6, 23, tzinfo=UTC)).current_streak == 0
    assert summary_view(PracticeSummary(), datetime(2026, 1, 6, tzinfo=UTC)).accuracy == 0.0


def test_summary_is_rebuilt_from_older_history() -> None:
    history = [
        entry(datetime(2025, 12, 1, tzinfo=UTC), 70, 35, 70_000, Granularity.WEEK),
        entry(datetime(2026, 1, 5, tzinfo=UTC), 10, 5, 10_000, Granularity.DAY),
        entry(datetime(2026, 1, 6, 9, tzinfo=UTC), 10, 10, 10_000),
        entry(datetime(2026, 1, 6, 18, tzinfo=UTC), 10, 10, 10_000),
        entry(datetime(2026, 1, 8, tzinfo=UTC), 10, 5, 10_000, Granularity.DAY),
    ]
    summary = summary_from_history(history)
    assert (summary.tests, summary.questions_answered, summary.correct) == (5, 110, 65)
    assert (summary.current_streak, summary.max_streak, summary.last_played_on) == (1, 2, date(2026, 1, 8))
