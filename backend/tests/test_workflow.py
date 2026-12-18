import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import date, timedelta

import pytest
from temporalio.client import (
    Client,
    WithStartWorkflowOperation,
    WorkflowExecutionStatus,
    WorkflowHandle,
    WorkflowUpdateFailedError,
)
from temporalio.common import WorkflowIDConflictPolicy
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Replayer

from sight_reading.models import (
    AbandonTestRequest,
    Answer,
    Granularity,
    LoginRequest,
    LoginResult,
    PasswordAttempt,
    PasswordRegistration,
    Scope,
    Settings,
    StartTestRequest,
    SubmitAnswerRequest,
    SubmitKeyAnswerRequest,
    PracticeSummary,
    UserState,
    UserWorkflowInput,
)
from sight_reading.keys import accidental_in_key
from sight_reading.notes import answer_for, midi_for
from sight_reading.temporal import create_worker
from sight_reading.workflows import GUEST_HISTORY_RETENTION_DAYS, LOCKOUT_DURATION, MAX_FAILED_LOGINS, UserWorkflow


@pytest.fixture
async def env() -> AsyncIterator[WorkflowEnvironment]:
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        yield env


TASK_QUEUE = f"test-{uuid.uuid4()}"


@pytest.fixture
async def client(env: WorkflowEnvironment) -> AsyncIterator[Client]:
    async with create_worker(env.client, task_queue=TASK_QUEUE):
        yield env.client


async def login(
    client: Client, name: str, continue_as_new_after_events: int | None = None
) -> tuple[LoginResult, WorkflowHandle]:
    start = WithStartWorkflowOperation(
        UserWorkflow.run,
        UserWorkflowInput(user_name=name, continue_as_new_after_events=continue_as_new_after_events),
        id=f"user-{name}",
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        task_queue=TASK_QUEUE,
    )
    result = await client.execute_update_with_start_workflow(
        UserWorkflow.login, LoginRequest(user_name=name), start_workflow_operation=start
    )
    return result, client.get_workflow_handle_for(UserWorkflow.run, f"user-{name}")


async def answer(handle: WorkflowHandle, test_id: str, index: int, ans: Answer, elapsed_ms: int = 1500):
    return await handle.execute_update(
        UserWorkflow.submit_answer,
        SubmitAnswerRequest(test_id=test_id, question_index=index, answer=ans, elapsed_ms=elapsed_ms),
    )


async def play(handle: WorkflowHandle, request: StartTestRequest | None = None) -> None:
    session = await handle.execute_update(UserWorkflow.start_test, request)
    for q in session.questions:
        await answer(handle, session.test_id, q.index, answer_for(q.note), elapsed_ms=2000)


async def test_login_creates_then_reuses_workflow(client: Client) -> None:
    first, handle = await login(client, "ada")
    assert first.settings == Settings()
    assert not first.returning_user
    assert not first.has_history

    await handle.execute_update(UserWorkflow.update_settings, Settings(num_questions=5, include_flats=True, grade_level=3))
    second, _ = await login(client, "ada")
    assert second.returning_user
    assert second.settings.num_questions == 5
    assert second.settings.include_flats
    assert second.settings.grade_level == 3


async def test_complete_test_is_recorded(client: Client) -> None:
    _, handle = await login(client, "bach")
    await handle.execute_update(UserWorkflow.update_settings, Settings(num_questions=4, scope=Scope.ALL))
    session = await handle.execute_update(UserWorkflow.start_test)
    assert len(session.questions) == 4
    assert session.key_signature is None

    wrong = Answer(letter="B" if session.questions[0].note.letter != "B" else "C")
    first = await answer(handle, session.test_id, 0, wrong, elapsed_ms=1000)
    assert not first.correct
    assert first.correct_answer == answer_for(session.questions[0].note)

    for q in session.questions[1:]:
        result = await answer(handle, session.test_id, q.index, answer_for(q.note), elapsed_ms=3000)
    assert result.test_complete and result.result is not None
    assert result.result.recorded
    assert result.result.accuracy == 0.75
    assert result.result.average_time_ms == 2500

    history = await handle.query(UserWorkflow.get_history)
    assert len(history.points) == 1
    assert history.points[0].accuracy == 0.75


async def test_summary_tracks_totals_and_daily_streaks(env: WorkflowEnvironment, client: Client) -> None:
    _, handle = await login(client, "joplin")
    await handle.execute_update(UserWorkflow.update_settings, Settings(num_questions=3))
    await play(handle)
    await play(handle)
    summary = await handle.query(UserWorkflow.get_summary)
    assert (summary.tests, summary.questions_answered, summary.correct) == (2, 6, 6)
    assert summary.total_time_ms == 12_000
    assert (summary.current_streak, summary.max_streak) == (1, 1)

    await env.sleep(timedelta(days=1))
    await play(handle)
    await env.sleep(timedelta(days=1))
    await play(handle)
    summary = await handle.query(UserWorkflow.get_summary)
    assert (summary.current_streak, summary.max_streak) == (3, 3)

    await env.sleep(timedelta(days=2))
    await play(handle, StartTestRequest(utc_offset_minutes=-300))
    summary = await handle.query(UserWorkflow.get_summary)
    assert (summary.tests, summary.current_streak, summary.max_streak) == (5, 1, 3)
    assert summary.utc_offset_minutes == -300


async def test_unrecorded_test_does_not_count(client: Client) -> None:
    _, handle = await login(client, "kodaly")
    session = await handle.execute_update(UserWorkflow.start_test)
    await handle.execute_update(UserWorkflow.abandon_test, AbandonTestRequest(test_id=session.test_id))
    summary = await handle.query(UserWorkflow.get_summary)
    assert (summary.tests, summary.current_streak, summary.last_played_on) == (0, 0, None)


async def test_sharps_use_a_key_signature_for_the_whole_test(client: Client) -> None:
    _, handle = await login(client, "byrd")
    settings = Settings(num_questions=20, scope=Scope.ALL, include_sharps=True, grade_level=2)
    await handle.execute_update(UserWorkflow.update_settings, settings)
    session = await handle.execute_update(UserWorkflow.start_test)
    key = session.key_signature
    assert key is not None and key.fifths > 0
    assert all(q.note.accidental == accidental_in_key(key, q.note.letter) for q in session.questions)
    assert (await handle.query(UserWorkflow.get_active_test)).key_signature == key


async def test_played_notes_are_marked_by_pitch(client: Client) -> None:
    _, handle = await login(client, "rachmaninoff")
    session = await handle.execute_update(UserWorkflow.start_test, None)
    assert session.require_octave
    first, second = session.questions[0].note, session.questions[1].note

    right = await answer(handle, session.test_id, 0, Answer(letter="C", played_midi=midi_for(first)))
    assert right.correct
    octave_up = await answer(handle, session.test_id, 1, Answer(letter="C", played_midi=midi_for(second) + 12))
    assert not octave_up.correct

    await handle.execute_update(UserWorkflow.update_settings, Settings(require_octave=False))
    third = session.questions[2].note
    any_octave = await answer(handle, session.test_id, 2, Answer(letter="C", played_midi=midi_for(third) - 12))
    assert any_octave.correct

    test = await handle.query(UserWorkflow.get_active_test)
    assert test is not None
    # Correctly played notes are recorded with the written spelling.
    assert test.answers[0].answer == Answer(
        letter=first.letter, accidental=first.accidental, played_midi=midi_for(first)
    )


async def test_out_of_order_answer_is_rejected(client: Client) -> None:
    _, handle = await login(client, "chopin")
    session = await handle.execute_update(UserWorkflow.start_test)
    with pytest.raises(WorkflowUpdateFailedError):
        await answer(handle, session.test_id, 1, answer_for(session.questions[1].note))
    with pytest.raises(WorkflowUpdateFailedError):
        await answer(handle, "test-999", 0, answer_for(session.questions[0].note))


async def test_timeout_with_one_answer_discards_test(env: WorkflowEnvironment, client: Client) -> None:
    _, handle = await login(client, "debussy")
    session = await handle.execute_update(UserWorkflow.start_test)
    await answer(handle, session.test_id, 0, answer_for(session.questions[0].note))

    await env.sleep(timedelta(seconds=Settings().question_timeout_seconds + 10))
    assert await handle.query(UserWorkflow.get_active_test) is None
    assert (await handle.query(UserWorkflow.get_history)).points == []


async def test_timeout_with_two_answers_records_partial_test(env: WorkflowEnvironment, client: Client) -> None:
    _, handle = await login(client, "elgar")
    session = await handle.execute_update(UserWorkflow.start_test)
    await answer(handle, session.test_id, 0, answer_for(session.questions[0].note), elapsed_ms=1000)
    await answer(handle, session.test_id, 1, Answer(letter="A", accidental="sharp"), elapsed_ms=3000)

    await env.sleep(timedelta(seconds=Settings().question_timeout_seconds + 10))
    assert await handle.query(UserWorkflow.get_active_test) is None
    [point] = (await handle.query(UserWorkflow.get_history)).points
    assert point.questions_answered == 2
    assert point.accuracy == 0.5
    assert point.average_time_ms == 2000


async def test_abandon_test(client: Client) -> None:
    _, handle = await login(client, "faure")
    session = await handle.execute_update(UserWorkflow.start_test)
    result = await handle.execute_update(UserWorkflow.abandon_test, AbandonTestRequest(test_id=session.test_id))
    assert not result.recorded
    assert await handle.query(UserWorkflow.get_active_test) is None


async def test_workflow_closes_after_history_retention(env: WorkflowEnvironment, client: Client) -> None:
    _, handle = await login(client, "grieg")
    await handle.execute_update(UserWorkflow.update_settings, Settings(history_retention_days=1))
    await env.sleep(timedelta(days=1, minutes=1))
    await handle.result()
    assert (await handle.describe()).status == WorkflowExecutionStatus.COMPLETED


async def test_guest_history_is_kept_for_48_hours(env: WorkflowEnvironment, client: Client) -> None:
    start = WithStartWorkflowOperation(
        UserWorkflow.run,
        UserWorkflowInput(user_name="Guest", guest=True, continue_as_new_after_events=30),
        id="guest-device",
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        task_queue=TASK_QUEUE,
    )
    first = await client.execute_update_with_start_workflow(
        UserWorkflow.login, LoginRequest(user_name="Guest"), start_workflow_operation=start
    )
    assert first.guest and first.settings.history_retention_days == GUEST_HISTORY_RETENTION_DAYS
    handle = client.get_workflow_handle_for(UserWorkflow.run, "guest-device")

    saved = await handle.execute_update(UserWorkflow.update_settings, Settings(history_retention_days=90))
    assert saved.history_retention_days == GUEST_HISTORY_RETENTION_DAYS
    # Still a guest after continue-as-new.
    await play(handle)
    await play(handle)
    assert (await handle.query(UserWorkflow.get_profile)).guest

    await env.sleep(timedelta(days=GUEST_HISTORY_RETENTION_DAYS, minutes=1))
    await handle.result()
    assert (await handle.describe()).status == WorkflowExecutionStatus.COMPLETED


async def test_continue_as_new_keeps_settings_and_summarises(client: Client) -> None:
    _, handle = await login(client, "holst", continue_as_new_after_events=40)
    settings = Settings(num_questions=3, include_sharps=True, history_retention_days=60)
    await handle.execute_update(UserWorkflow.update_settings, settings)

    first_run = (await handle.describe()).run_id
    for _ in range(4):
        session = await handle.execute_update(UserWorkflow.start_test)
        for q in session.questions:
            await answer(handle, session.test_id, q.index, answer_for(q.note))

    latest = client.get_workflow_handle_for(UserWorkflow.run, handle.id)
    assert (await latest.describe()).run_id != first_run
    assert await latest.query(UserWorkflow.get_settings) == settings
    history = await latest.query(UserWorkflow.get_history)
    assert sum(p.tests for p in history.points) == 4
    assert any(p.granularity == Granularity.DAY for p in history.points)
    summary = await latest.query(UserWorkflow.get_summary)
    assert summary.tests == 4
    assert summary.current_streak == 1


async def test_force_continue_as_new_keeps_state(client: Client) -> None:
    _, handle = await login(client, "elgar")
    settings = Settings(num_questions=3, include_flats=True, grade_level=6)
    await handle.execute_update(UserWorkflow.update_settings, settings)
    session = await handle.execute_update(UserWorkflow.start_test)
    for q in session.questions:
        await answer(handle, session.test_id, q.index, answer_for(q.note))

    first_run = (await handle.describe()).run_id
    await handle.signal(UserWorkflow.force_continue_as_new)

    latest = client.get_workflow_handle_for(UserWorkflow.run, handle.id)
    for _ in range(50):
        if (await latest.describe()).run_id != first_run:
            break
        await asyncio.sleep(0.1)
    else:
        pytest.fail("workflow did not continue as new")
    assert await latest.query(UserWorkflow.get_settings) == settings
    assert sum(p.tests for p in (await latest.query(UserWorkflow.get_history)).points) == 1
    assert (await latest.execute_update(UserWorkflow.start_test)).key_signature is not None


async def test_history_replays_deterministically(env: WorkflowEnvironment, client: Client) -> None:
    _, handle = await login(client, "ives")
    await handle.execute_update(UserWorkflow.update_settings, Settings(include_sharps=True, include_flats=True))
    session = await handle.execute_update(UserWorkflow.start_test)
    for q in session.questions[:3]:
        await answer(handle, session.test_id, q.index, answer_for(q.note))
    await env.sleep(timedelta(seconds=Settings().question_timeout_seconds + 10))

    replayer = Replayer(workflows=[UserWorkflow], data_converter=pydantic_data_converter)
    await replayer.replay_workflow(await handle.fetch_history())


async def password_account(client: Client, name: str, password_hash: str = "hash") -> WorkflowHandle:
    start = WithStartWorkflowOperation(
        UserWorkflow.run,
        UserWorkflowInput(user_name=name),
        id=f"user-{name}",
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        task_queue=TASK_QUEUE,
    )
    challenge = await client.execute_update_with_start_workflow(
        UserWorkflow.password_challenge, start_workflow_operation=start
    )
    assert challenge.password_hash is None and challenge.locked_until is None
    handle = client.get_workflow_handle_for(UserWorkflow.run, f"user-{name}")
    first = await handle.execute_update(
        UserWorkflow.register_password, PasswordRegistration(user_name=name, password_hash=password_hash)
    )
    assert not first.returning_user
    return handle


async def attempt(handle: WorkflowHandle, success: bool):
    return await handle.execute_update(
        UserWorkflow.record_password_attempt, PasswordAttempt(user_name="x", success=success)
    )


async def test_password_is_claimed_once(client: Client) -> None:
    handle = await password_account(client, "jenkins", "hash-1")
    assert (await handle.execute_update(UserWorkflow.password_challenge)).password_hash == "hash-1"
    with pytest.raises(WorkflowUpdateFailedError):
        await handle.execute_update(
            UserWorkflow.register_password, PasswordRegistration(user_name="jenkins", password_hash="hash-2")
        )
    # A password account can't be entered through the Google login update.
    with pytest.raises(WorkflowUpdateFailedError):
        await handle.execute_update(UserWorkflow.login, LoginRequest(user_name="jenkins"))


async def test_successful_attempt_logs_in_and_resets_failures(client: Client) -> None:
    handle = await password_account(client, "kodaly")
    assert (await attempt(handle, False)).attempts_remaining == MAX_FAILED_LOGINS - 1
    assert (await attempt(handle, False)).attempts_remaining == MAX_FAILED_LOGINS - 2
    result = await attempt(handle, True)
    assert result.login is not None and result.login.returning_user
    assert (await handle.query(UserWorkflow.get_profile)).returning_user
    assert (await attempt(handle, False)).attempts_remaining == MAX_FAILED_LOGINS - 1


async def test_ten_failures_lock_the_account_for_ten_minutes(env: WorkflowEnvironment, client: Client) -> None:
    handle = await password_account(client, "liszt")
    for _ in range(MAX_FAILED_LOGINS - 1):
        assert (await attempt(handle, False)).locked_until is None
    locked = await attempt(handle, False)
    assert locked.locked_until is not None and locked.login is None

    # While locked even the right password is refused.
    assert (await attempt(handle, True)).login is None
    assert (await handle.execute_update(UserWorkflow.password_challenge)).locked_until == locked.locked_until

    await env.sleep(LOCKOUT_DURATION + timedelta(seconds=1))
    assert (await handle.execute_update(UserWorkflow.password_challenge)).locked_until is None
    assert (await attempt(handle, True)).login is not None


async def test_password_survives_continue_as_new(client: Client) -> None:
    handle = await password_account(client, "mahler", "hash-m")
    await attempt(handle, False)
    first_run = (await handle.describe()).run_id
    await handle.signal(UserWorkflow.force_continue_as_new)

    latest = client.get_workflow_handle_for(UserWorkflow.run, handle.id)
    for _ in range(50):
        if (await latest.describe()).run_id != first_run:
            break
        await asyncio.sleep(0.1)
    else:
        pytest.fail("workflow did not continue as new")
    assert (await latest.execute_update(UserWorkflow.password_challenge)).password_hash == "hash-m"
    assert (await attempt(latest, False)).attempts_remaining == MAX_FAILED_LOGINS - 2


# ----- Name the Key -----


async def key_answer(handle: WorkflowHandle, test_id: str, index: int, fifths: int, elapsed_ms: int = 1500):
    return await handle.execute_update(
        UserWorkflow.submit_key_answer,
        SubmitKeyAnswerRequest(test_id=test_id, question_index=index, fifths=fifths, elapsed_ms=elapsed_ms),
    )


async def test_name_the_key_is_recorded_in_its_own_history(client: Client) -> None:
    _, handle = await login(client, "byrd")
    await handle.execute_update(UserWorkflow.update_settings, Settings(num_questions=4, grade_level=3))
    session = await handle.execute_update(UserWorkflow.start_key_test)
    assert len(session.questions) == 4
    assert [c.fifths for c in session.choices] == [0, 1, 2, 3, -1, -2, -3]

    first = await key_answer(handle, session.test_id, 0, session.questions[0].key.fifths, elapsed_ms=1000)
    assert first.correct and not first.test_complete
    wrong = (session.questions[1].key.fifths + 1) % 4
    second = await key_answer(handle, session.test_id, 1, wrong, elapsed_ms=3000)
    assert not second.correct and second.correct_fifths == session.questions[1].key.fifths
    for q in session.questions[2:]:
        last = await key_answer(handle, session.test_id, q.index, q.key.fifths, elapsed_ms=2000)
    assert last.test_complete and last.result is not None
    assert last.result.accuracy == 0.75 and last.result.average_time_ms == 2000

    history = await handle.query(UserWorkflow.get_history)
    [point] = history.key_points
    assert (point.tests, point.questions_answered, point.accuracy) == (1, 4, 0.75)
    # Name the Note's history is untouched.
    assert history.points == []


async def test_name_the_key_relative_minor_counts(client: Client) -> None:
    _, handle = await login(client, "tallis")
    await handle.execute_update(UserWorkflow.update_settings, Settings(num_questions=20, grade_level=2))
    session = await handle.execute_update(UserWorkflow.start_key_test)
    minor = next(q for q in session.questions if q.key.mode == "minor" and q.key.fifths != 0)
    for q in session.questions[: minor.index]:
        await key_answer(handle, session.test_id, q.index, q.key.fifths)
    # The signature is the answer: E minor's one sharp is G major's too.
    assert (await key_answer(handle, session.test_id, minor.index, minor.key.fifths)).correct


async def test_name_the_key_times_out_like_name_the_note(env: WorkflowEnvironment, client: Client) -> None:
    _, handle = await login(client, "purcell")
    session = await handle.execute_update(UserWorkflow.start_key_test)
    for q in session.questions[:2]:
        await key_answer(handle, session.test_id, q.index, q.key.fifths)
    await env.sleep(timedelta(seconds=Settings().question_timeout_seconds + 10))
    history = await handle.query(UserWorkflow.get_history)
    [point] = history.key_points
    assert point.questions_answered == 2 and point.accuracy == 1


async def test_name_the_key_abandon_and_out_of_order(client: Client) -> None:
    _, handle = await login(client, "gibbons")
    session = await handle.execute_update(UserWorkflow.start_key_test)
    with pytest.raises(WorkflowUpdateFailedError):
        await key_answer(handle, session.test_id, 1, 0)
    result = await handle.execute_update(UserWorkflow.abandon_key_test, AbandonTestRequest(test_id=session.test_id))
    assert not result.recorded
    assert (await handle.query(UserWorkflow.get_history)).key_points == []


async def test_name_the_key_history_survives_continue_as_new(client: Client) -> None:
    _, handle = await login(client, "dowland")
    await handle.execute_update(UserWorkflow.update_settings, Settings(num_questions=3))
    session = await handle.execute_update(UserWorkflow.start_key_test)
    for q in session.questions:
        await key_answer(handle, session.test_id, q.index, q.key.fifths)

    first_run = (await handle.describe()).run_id
    await handle.signal(UserWorkflow.force_continue_as_new)
    latest = client.get_workflow_handle_for(UserWorkflow.run, handle.id)
    for _ in range(50):
        if (await latest.describe()).run_id != first_run:
            break
        await asyncio.sleep(0.1)
    assert (await latest.describe()).run_id != first_run
    [point] = (await latest.query(UserWorkflow.get_history)).key_points
    assert point.tests == 1 and point.accuracy == 1


# ----- the streak over every game -----


async def test_streak_counts_a_day_of_any_game(env: WorkflowEnvironment, client: Client) -> None:
    _, handle = await login(client, "satie")
    await handle.execute_update(UserWorkflow.update_settings, Settings(num_questions=3))
    # Day 1: Name the Note.
    await play(handle)
    # Day 2: Name the Key only.
    await env.sleep(timedelta(days=1))
    session = await handle.execute_update(UserWorkflow.start_key_test)
    for q in session.questions:
        await key_answer(handle, session.test_id, q.index, q.key.fifths)
    home = await handle.query(UserWorkflow.get_home_summary)
    assert (home.streak.current_streak, home.streak.max_streak) == (2, 2)
    assert (home.notes.tests, home.keys.tests) == (1, 1)
    # Name the Note's own record of streaks is unchanged by other games.
    assert (await handle.query(UserWorkflow.get_summary)).current_streak == 1


async def test_streak_from_older_state_carries_on(client: Client) -> None:
    # State saved before the streak over every game existed: it starts from Name the Note's.
    notes = PracticeSummary(tests=4, current_streak=3, max_streak=5, last_played_on=date(2026, 1, 5))
    start = WithStartWorkflowOperation(
        UserWorkflow.run,
        UserWorkflowInput(user_name="ravel", state=UserState(user_name="ravel", summary=notes)),
        id="user-ravel",
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        task_queue=TASK_QUEUE,
    )
    await client.execute_update_with_start_workflow(
        UserWorkflow.login, LoginRequest(user_name="ravel"), start_workflow_operation=start
    )
    handle = client.get_workflow_handle_for(UserWorkflow.run, "user-ravel")
    streak = (await handle.query(UserWorkflow.get_home_summary)).streak
    assert (streak.current_streak, streak.max_streak, streak.last_played_on) == (3, 5, date(2026, 1, 5))
