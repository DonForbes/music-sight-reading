"""The long-running per-user workflow that owns all sight-reading data."""

import asyncio
from datetime import datetime, timedelta

from temporalio import workflow
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from .models import (
        AbandonTestRequest,
        ActiveTest,
        AnsweredQuestion,
        AnswerResult,
        Granularity,
        HistoryEntry,
        HistoryResponse,
        LoginRequest,
        LoginResult,
        Settings,
        SubmitAnswerRequest,
        TestOutcome,
        TestQuestion,
        TestResult,
        TestSession,
        UserState,
        UserWorkflowInput,
    )
    from .keys import pick_key_signature
    from .notes import answer_for, is_correct, pick_notes
    from .summary import summarise, to_points

RETURNING_USER_WINDOW = timedelta(days=40)


@workflow.defn
class UserWorkflow:
    """Holds one user's settings and test history for as long as they keep practising.

    The main loop sleeps on a single deadline: the question timeout while a test
    is running, otherwise the history-retention period. Every update pushes the
    deadline out; if it expires with no test running, the workflow completes.
    """

    @workflow.init
    def __init__(self, input: UserWorkflowInput) -> None:
        self._state = input.state or UserState(user_name=input.user_name)
        self._continue_as_new_after_events = input.continue_as_new_after_events
        self._interactions = 0
        self._force_continue_as_new = False

    @workflow.run
    async def run(self, input: UserWorkflowInput) -> None:
        if self._state.last_activity_at is None:
            self._state.last_activity_at = workflow.now()

        while True:
            if self._should_continue_as_new():
                await workflow.wait_condition(workflow.all_handlers_finished)
                self._state.history = summarise(self._state.history)
                workflow.continue_as_new(
                    UserWorkflowInput(
                        user_name=self._state.user_name,
                        state=self._state,
                        continue_as_new_after_events=self._continue_as_new_after_events,
                    )
                )

            seen = self._interactions
            remaining = self._deadline() - workflow.now()
            if remaining > timedelta(0):
                try:
                    await workflow.wait_condition(
                        lambda: self._interactions != seen or self._should_continue_as_new(),
                        timeout=remaining,
                    )
                    continue
                except asyncio.TimeoutError:
                    pass
            if self._interactions != seen:
                continue

            if self._state.active_test is not None:
                workflow.logger.info("Question timed out, closing test")
                self._finish_test(TestOutcome.TIMED_OUT)
                continue

            workflow.logger.info("No activity within history retention, closing workflow")
            break

        await workflow.wait_condition(workflow.all_handlers_finished)

    # ----- updates -----

    @workflow.update
    def login(self, request: LoginRequest) -> LoginResult:
        now = workflow.now()
        last_seen = self._state.last_login_at
        self._state.last_login_at = now
        self._state.user_name = request.user_name
        self._touch()
        return LoginResult(
            user_id=workflow.info().workflow_id,
            user_name=self._state.user_name,
            settings=self._state.settings,
            returning_user=last_seen is not None and now - last_seen <= RETURNING_USER_WINDOW,
            last_seen_at=last_seen,
            has_history=bool(self._state.history),
        )

    @workflow.update
    def update_settings(self, settings: Settings) -> Settings:
        self._state.settings = settings
        self._touch()
        return settings

    @workflow.update
    def start_test(self) -> TestSession:
        if self._state.active_test is not None:
            self._finish_test(TestOutcome.ABANDONED)

        settings = self._state.settings
        rng = workflow.random()
        # Tests started before this patch picked accidentals at random; replay them that way.
        key = pick_key_signature(settings, rng) if workflow.patched("key-signatures") else None
        self._state.tests_started += 1
        test = ActiveTest(
            test_id=f"test-{self._state.tests_started}",
            started_at=workflow.now(),
            notes=pick_notes(settings, rng, key),
            key_signature=key,
        )
        self._state.active_test = test
        self._touch()
        return TestSession(
            test_id=test.test_id,
            started_at=test.started_at,
            question_timeout_seconds=settings.question_timeout_seconds,
            include_sharps=settings.include_sharps,
            include_flats=settings.include_flats,
            key_signature=key,
            questions=[TestQuestion(index=i, note=note) for i, note in enumerate(test.notes)],
        )

    @workflow.update
    def submit_answer(self, request: SubmitAnswerRequest) -> AnswerResult:
        test = self._require_active_test(request.test_id)
        note = test.notes[request.question_index]
        timeout_ms = self._state.settings.question_timeout_seconds * 1000
        correct = is_correct(note, request.answer)
        test.answers.append(
            AnsweredQuestion(
                index=request.question_index,
                note=note,
                answer=request.answer,
                correct=correct,
                elapsed_ms=min(request.elapsed_ms, timeout_ms),
            )
        )
        self._touch()

        complete = len(test.answers) == len(test.notes)
        return AnswerResult(
            question_index=request.question_index,
            correct=correct,
            correct_answer=answer_for(note),
            test_complete=complete,
            result=self._finish_test(TestOutcome.COMPLETED) if complete else None,
        )

    @submit_answer.validator
    def _validate_submit_answer(self, request: SubmitAnswerRequest) -> None:
        test = self._require_active_test(request.test_id)
        if request.question_index != len(test.answers):
            raise ApplicationError(
                f"Expected an answer to question {len(test.answers)}, got {request.question_index}",
                type="OutOfOrderAnswer",
            )

    @workflow.update
    def abandon_test(self, request: AbandonTestRequest) -> TestResult:
        self._require_active_test(request.test_id)
        self._touch()
        return self._finish_test(TestOutcome.ABANDONED)

    @abandon_test.validator
    def _validate_abandon_test(self, request: AbandonTestRequest) -> None:
        self._require_active_test(request.test_id)

    # ----- signals -----

    @workflow.signal
    def force_continue_as_new(self) -> None:
        """Start a fresh run, e.g. so a run stuck on a pre-patch code path picks up the new one."""
        self._force_continue_as_new = True

    # ----- queries -----

    @workflow.query
    def get_settings(self) -> Settings:
        return self._state.settings

    @workflow.query
    def get_history(self) -> HistoryResponse:
        return HistoryResponse(user_name=self._state.user_name, points=to_points(self._state.history))

    @workflow.query
    def get_active_test(self) -> ActiveTest | None:
        return self._state.active_test

    # ----- helpers -----

    def _touch(self) -> None:
        self._state.last_activity_at = workflow.now()
        self._interactions += 1

    def _deadline(self) -> datetime:
        assert self._state.last_activity_at is not None
        if self._state.active_test is not None:
            wait = timedelta(seconds=self._state.settings.question_timeout_seconds)
        else:
            wait = timedelta(days=self._state.settings.history_retention_days)
        return self._state.last_activity_at + wait

    def _should_continue_as_new(self) -> bool:
        if self._force_continue_as_new:
            return True
        info = workflow.info()
        if info.is_continue_as_new_suggested():
            return True
        limit = self._continue_as_new_after_events
        return limit is not None and info.get_current_history_length() >= limit

    def _require_active_test(self, test_id: str) -> ActiveTest:
        test = self._state.active_test
        if test is None or test.test_id != test_id:
            raise ApplicationError(f"Test {test_id} is not in progress", type="TestNotActive")
        return test

    def _finish_test(self, outcome: TestOutcome) -> TestResult:
        test = self._state.active_test
        assert test is not None
        answers = test.answers
        answered = len(answers)
        correct = sum(a.correct for a in answers)
        total_time_ms = sum(a.elapsed_ms for a in answers)
        # A test cut short with one answer or fewer says nothing useful, so drop it.
        recorded = outcome == TestOutcome.COMPLETED or answered > 1
        if recorded:
            self._state.history.append(
                HistoryEntry(
                    period_start=test.started_at,
                    granularity=Granularity.TEST,
                    tests=1,
                    questions_answered=answered,
                    correct=correct,
                    total_time_ms=total_time_ms,
                )
            )
        self._state.active_test = None
        return TestResult(
            test_id=test.test_id,
            started_at=test.started_at,
            completed_at=workflow.now(),
            outcome=outcome,
            total_questions=len(test.notes),
            questions=answers,
            accuracy=correct / answered if answered else 0.0,
            average_time_ms=total_time_ms / answered if answered else 0.0,
            recorded=recorded,
        )
