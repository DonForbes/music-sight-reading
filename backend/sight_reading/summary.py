"""History roll-ups applied when the workflow continues-as-new, and the practice summary."""

import json
from collections.abc import Callable
from datetime import date, datetime, timedelta

from .models import (
    GameTotals,
    Granularity,
    HistoryEntry,
    HistoryPoint,
    HomeSummary,
    PracticeStreak,
    PracticeSummary,
    SightReadingTotals,
    SummaryResponse,
)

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


def _advance_streak(summary: PracticeSummary | PracticeStreak, played_on: date) -> None:
    last = summary.last_played_on
    # A second practice on the same day, or an earlier one after a time-zone change, adds nothing.
    if last is not None and played_on <= last:
        return
    if last is not None and played_on - last == timedelta(days=1):
        summary.current_streak += 1
    else:
        summary.current_streak = 1
    summary.max_streak = max(summary.max_streak, summary.current_streak)
    summary.last_played_on = played_on


def record_practice_day(streak: PracticeStreak, at: datetime, utc_offset_minutes: int) -> None:
    """Counts some practice at `at` (a recorded test or a submitted sight-reading score) towards the
    streak over every game, on the player's local day."""
    streak.utc_offset_minutes = utc_offset_minutes
    _advance_streak(streak, (at + timedelta(minutes=utc_offset_minutes)).date())


def streak_from(summary: PracticeSummary) -> PracticeStreak:
    """The streak over every game for state saved before it existed: Name the Note's streak, the
    only one there was."""
    return PracticeStreak(
        current_streak=summary.current_streak,
        max_streak=summary.max_streak,
        last_played_on=summary.last_played_on,
        utc_offset_minutes=summary.utc_offset_minutes,
    )


def record_test(
    summary: PracticeSummary,
    started_at: datetime,
    utc_offset_minutes: int,
    questions_answered: int,
    correct: int,
    total_time_ms: int,
) -> None:
    """Adds a recorded test to the totals; its local start date extends or restarts the streak."""
    summary.tests += 1
    summary.questions_answered += questions_answered
    summary.correct += correct
    summary.total_time_ms += total_time_ms
    summary.utc_offset_minutes = utc_offset_minutes
    _advance_streak(summary, (started_at + timedelta(minutes=utc_offset_minutes)).date())


def summary_from_history(entries: list[HistoryEntry]) -> PracticeSummary:
    """Rebuilds a summary for state saved before summaries existed.

    Days come from UTC timestamps, and weeks rolled up from history count towards the totals
    but not the streaks, since the days they were played on are lost.
    """
    summary = PracticeSummary(
        tests=sum(e.tests for e in entries),
        questions_answered=sum(e.questions_answered for e in entries),
        correct=sum(e.correct for e in entries),
        total_time_ms=sum(e.total_time_ms for e in entries),
    )
    days = sorted({e.period_start.date() for e in entries if e.granularity != Granularity.WEEK})
    for day in days:
        _advance_streak(summary, day)
    return summary


def game_totals(summary: PracticeSummary) -> GameTotals:
    answered = summary.questions_answered
    return GameTotals(
        tests=summary.tests,
        questions_answered=answered,
        accuracy=summary.correct / answered if answered else 0.0,
        average_time_ms=summary.total_time_ms / answered if answered else 0.0,
    )


def summary_view(home: HomeSummary, now: datetime) -> SummaryResponse:
    """The home screen's summary as of `now`: each game's totals, and the streak over every game,
    which drops to 0 once a whole local day passes without any practice."""
    streak = home.streak
    today = (now + timedelta(minutes=streak.utc_offset_minutes)).date()
    last = streak.last_played_on
    streak_alive = last is not None and today - last <= timedelta(days=1)
    submissions = home.sight_reading_submissions
    return SummaryResponse(
        notes=game_totals(home.notes),
        keys=game_totals(home.keys),
        sight_reading=SightReadingTotals(
            submissions=submissions,
            average_score=home.sight_reading_total_score / submissions if submissions else 0.0,
            best_score=home.sight_reading_best_score,
        ),
        current_streak=streak.current_streak if streak_alive else 0,
        max_streak=streak.max_streak,
        last_played_on=last,
    )
