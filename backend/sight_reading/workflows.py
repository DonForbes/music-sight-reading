"""The long-running per-user workflow that owns all sight-reading data."""

import asyncio
from datetime import datetime, timedelta

from temporalio import workflow
from temporalio.exceptions import ApplicationError, WorkflowAlreadyStartedError
from temporalio.workflow import ParentClosePolicy

with workflow.unsafe.imports_passed_through():
    from .models import (
        AbandonTestRequest,
        ActiveTest,
        ComposeTuneRequest,
        AnsweredQuestion,
        AnswerResult,
        Granularity,
        HistoryEntry,
        HistoryResponse,
        LoginRequest,
        LoginResult,
        PasswordAttempt,
        PasswordAttemptResult,
        PasswordChallenge,
        PasswordRegistration,
        PracticeSummary,
        Settings,
        StartTestRequest,
        SubmitAnswerRequest,
        TestOutcome,
        TestQuestion,
        TestResult,
        TestSession,
        Tune,
        UserState,
        UserWorkflowInput,
    )
    from .keys import pick_key_signature
    from .notes import answer_for, is_correct, pick_notes, recorded_answer
    from .pieces import PIECE_NAME_ALPHABET, PIECE_WORKFLOW_TYPE, PieceRequest, piece_workflow_id
    from .summary import record_test, summarise, summary_from_history, to_points

RETURNING_USER_WINDOW = timedelta(days=40)
# Consecutive wrong passwords that lock an account, and for how long.
MAX_FAILED_LOGINS = 10
LOCKOUT_DURATION = timedelta(minutes=10)
# Guests can't change this: a guest who stops playing for two days is forgotten.
GUEST_HISTORY_RETENTION_DAYS = 2
# Sight-reading pieces remembered per user; the UI offers the latest ten.
MAX_TUNES = 50
# Random piece names tried before giving up, if the names drawn are already in use.
PIECE_NAME_ATTEMPTS = 10


@workflow.defn
class UserWorkflow:
    """Holds one user's settings and test history for as long as they keep practising.

    The main loop sleeps on a single deadline: the question timeout while a test
    is running, otherwise the history-retention period. Every update pushes the
    deadline out; if it expires with no test running, the workflow completes.
    """

    @workflow.init
    def __init__(self, input: UserWorkflowInput) -> None:
        self._state = input.state or UserState(user_name=input.user_name, guest=input.guest)
        if self._state.guest:
            self._state.settings = self._guest_settings(self._state.settings)
        if self._state.summary is None:
            self._state.summary = summary_from_history(self._state.history)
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
        """Sign-in for accounts the API has already authenticated (Google)."""
        return self._login(request.user_name)

    @login.validator
    def _validate_login(self, request: LoginRequest) -> None:
        if self._state.password_hash is not None:
            raise ApplicationError("This account signs in with a password", type="PasswordRequired")

    @workflow.update
    def password_challenge(self) -> PasswordChallenge:
        """Step one of a password sign-in: the API checks the password against this hash."""
        return PasswordChallenge(password_hash=self._state.password_hash, locked_until=self._locked_until())

    @workflow.update
    def register_password(self, request: PasswordRegistration) -> LoginResult:
        """Claims an account that has no password yet (a new username)."""
        self._state.password_hash = request.password_hash
        self._state.failed_logins = 0
        return self._login(request.user_name)

    @register_password.validator
    def _validate_register_password(self, request: PasswordRegistration) -> None:
        if self._state.password_hash is not None:
            raise ApplicationError("That username has just been taken", type="UsernameTaken")

    @workflow.update
    def record_password_attempt(self, attempt: PasswordAttempt) -> PasswordAttemptResult:
        """Step two: the API reports whether the password matched; repeated failures lock the account."""
        locked_until = self._locked_until()
        if locked_until is not None:
            return PasswordAttemptResult(locked_until=locked_until)
        if attempt.success:
            self._state.failed_logins = 0
            return PasswordAttemptResult(login=self._login(attempt.user_name), attempts_remaining=MAX_FAILED_LOGINS)

        # Failures don't count as activity, so they don't keep an idle account alive.
        self._state.failed_logins += 1
        if self._state.failed_logins >= MAX_FAILED_LOGINS:
            workflow.logger.info("Too many failed logins, locking account")
            self._state.failed_logins = 0
            self._state.locked_until = workflow.now() + LOCKOUT_DURATION
            return PasswordAttemptResult(locked_until=self._state.locked_until)
        return PasswordAttemptResult(attempts_remaining=MAX_FAILED_LOGINS - self._state.failed_logins)

    @workflow.update
    def update_settings(self, settings: Settings) -> Settings:
        if self._state.guest:
            settings = self._guest_settings(settings)
        self._state.settings = settings
        self._touch()
        return settings

    @workflow.update
    def start_test(self, request: StartTestRequest | None = None) -> TestSession:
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
            utc_offset_minutes=request.utc_offset_minutes if request else 0,
        )
        self._state.active_test = test
        self._touch()
        return TestSession(
            test_id=test.test_id,
            started_at=test.started_at,
            question_timeout_seconds=settings.question_timeout_seconds,
            include_sharps=settings.include_sharps,
            include_flats=settings.include_flats,
            include_accidentals=settings.include_accidentals,
            require_octave=settings.require_octave,
            key_signature=key,
            questions=[TestQuestion(index=i, note=note) for i, note in enumerate(test.notes)],
        )

    @workflow.update
    def submit_answer(self, request: SubmitAnswerRequest) -> AnswerResult:
        test = self._require_active_test(request.test_id)
        note = test.notes[request.question_index]
        timeout_ms = self._state.settings.question_timeout_seconds * 1000
        correct = is_correct(note, request.answer, self._state.settings.require_octave)
        test.answers.append(
            AnsweredQuestion(
                index=request.question_index,
                note=note,
                answer=recorded_answer(note, request.answer, correct),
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

    @workflow.update
    def add_tune(self, tune: Tune) -> Tune:
        """Records a piece from the shared cache that the API has picked for this user."""
        return self._record_tune(tune)

    @workflow.update
    async def compose_tune(self, request: ComposeTuneRequest) -> Tune:
        """Starts a new piece at the user's grade and records it.

        The piece is a child PieceWorkflow on the composer's task queue. It is abandoned rather than
        closed with this workflow, so it keeps running and stays in the shared cache for other users,
        whatever happens to this one.
        """
        rng = workflow.random()
        for _ in range(PIECE_NAME_ATTEMPTS):
            name = "".join(rng.choice(PIECE_NAME_ALPHABET) for _ in range(3))
            try:
                piece = await workflow.start_child_workflow(
                    PIECE_WORKFLOW_TYPE,
                    PieceRequest(grade=request.grade, name=name, keep_days=request.keep_days),
                    id=piece_workflow_id(name),
                    task_queue=request.task_queue,
                    parent_close_policy=ParentClosePolicy.ABANDON,
                )
            except WorkflowAlreadyStartedError:
                continue
            return self._record_tune(
                Tune(name=name, run_id=piece.first_execution_run_id, grade=request.grade, created_at=workflow.now())
            )
        raise ApplicationError("Could not find a free name for a new piece; please try again", type="NoFreePieceName")

    # ----- signals -----

    @workflow.signal
    def force_continue_as_new(self) -> None:
        """Start a fresh run, e.g. so a run stuck on a pre-patch code path picks up the new one."""
        self._force_continue_as_new = True

    # ----- queries -----

    @workflow.query
    def get_profile(self) -> LoginResult:
        """The signed-in user's details, as returned by their latest login."""
        return self._login_result(self._state.previous_login_at)

    @workflow.query
    def get_settings(self) -> Settings:
        return self._state.settings

    @workflow.query
    def get_history(self) -> HistoryResponse:
        return HistoryResponse(user_name=self._state.user_name, points=to_points(self._state.history))

    @workflow.query
    def get_summary(self) -> PracticeSummary:
        """Raw totals; the API judges whether the streak is still alive against the real clock."""
        assert self._state.summary is not None
        return self._state.summary

    @workflow.query
    def get_active_test(self) -> ActiveTest | None:
        return self._state.active_test

    @workflow.query
    def get_tunes(self) -> list[Tune]:
        """The pieces the user has been given, newest first."""
        return self._state.tunes

    # ----- helpers -----

    def _record_tune(self, tune: Tune) -> Tune:
        tune = tune.model_copy(update={"shown_at": workflow.now()})
        others = [t for t in self._state.tunes if (t.name, t.run_id) != (tune.name, tune.run_id)]
        self._state.tunes = [tune, *others][:MAX_TUNES]
        self._touch()
        return tune

    def _login(self, user_name: str) -> LoginResult:
        self._state.previous_login_at = self._state.last_login_at
        self._state.last_login_at = workflow.now()
        self._state.user_name = user_name
        self._touch()
        return self._login_result(self._state.previous_login_at)

    def _login_result(self, last_seen: datetime | None) -> LoginResult:
        return LoginResult(
            user_id=workflow.info().workflow_id,
            user_name=self._state.user_name,
            settings=self._state.settings,
            returning_user=last_seen is not None
            and self._state.last_login_at is not None
            and self._state.last_login_at - last_seen <= RETURNING_USER_WINDOW,
            last_seen_at=last_seen,
            has_history=bool(self._state.history),
            guest=self._state.guest,
        )

    @staticmethod
    def _guest_settings(settings: Settings) -> Settings:
        return settings.model_copy(update={"history_retention_days": GUEST_HISTORY_RETENTION_DAYS})

    def _locked_until(self) -> datetime | None:
        until = self._state.locked_until
        return until if until is not None and until > workflow.now() else None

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
            assert self._state.summary is not None
            record_test(
                self._state.summary, test.started_at, test.utc_offset_minutes, answered, correct, total_time_ms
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
