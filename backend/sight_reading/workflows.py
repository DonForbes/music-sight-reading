"""The long-running per-user workflow that owns all sight-reading data."""

import asyncio
from datetime import datetime, timedelta

from temporalio import workflow
from temporalio.exceptions import ApplicationError, NexusOperationError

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
        PasswordAttempt,
        PasswordAttemptResult,
        PasswordChallenge,
        PasswordRegistration,
        PieceRequest,
        PieceView,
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
    from .composer_service import (
        PIECE_KEEP_DAYS,
        ComposerService,
        FindPieceInput,
        GetPieceInput,
        KeepPieceInput,
        PieceKey,
        PieceRef,
        PieceResult,
        StartPieceInput,
    )
    from .summary import record_test, summarise, summary_from_history, to_points

RETURNING_USER_WINDOW = timedelta(days=40)
# Consecutive wrong passwords that lock an account, and for how long.
MAX_FAILED_LOGINS = 10
LOCKOUT_DURATION = timedelta(minutes=10)
# Guests can't change this: a guest who stops playing for two days is forgotten.
GUEST_HISTORY_RETENTION_DAYS = 2
# Sight-reading pieces remembered per user, so they aren't given the same one twice; the UI lists
# those shown in the last PIECE_KEEP_DAYS.
MAX_TUNES = 50
# Each call to the composer's Nexus operations; they answer in a moment.
NEXUS_TIMEOUT = timedelta(seconds=30)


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
    async def request_piece(self, request: PieceRequest) -> PieceView:
        """A sight-reading piece for the user, with its MusicXML once it is ready.

        With a name and run ID, it is one of the user's pieces: opened again, or polled while it
        is composed. Without, it is a new piece: the one still being composed for the user if there
        is one, else a ready piece at their grade from the shared cache that they haven't seen,
        else a newly started one.

        Whenever a ready piece is returned, the user is about to play it: it goes to the top of their
        list, and the composer is asked (keep_piece) to keep it for another PIECE_KEEP_DAYS.

        Every piece lives in the composer's namespace and is reached through Nexus. Only its index
        entry (Tune) is kept here; the MusicXML is passed straight back to the caller.
        """
        composer = workflow.create_nexus_client(service=ComposerService, endpoint=request.endpoint)
        self._touch()
        if request.name is not None and request.run_id is not None:
            return await self._open_piece(composer, PieceKey(name=request.name, run_id=request.run_id))
        if request.name is not None or request.run_id is not None:
            raise ApplicationError("Give both the piece's name and run ID, or neither", type="InvalidPieceRequest")

        tunes = self._state.tunes
        if tunes and tunes[0].status == "composing":
            piece = await self._open_piece(composer, PieceKey(name=tunes[0].name, run_id=tunes[0].run_id))
            if piece.status in ("composing", "ready"):
                return piece

        grade = self._state.settings.grade_level
        seen = [PieceKey(name=t.name, run_id=t.run_id) for t in tunes]
        found = await composer.execute_operation(
            ComposerService.find_piece, FindPieceInput(grade=grade, exclude=seen), schedule_to_close_timeout=NEXUS_TIMEOUT
        )
        if found.piece is not None:
            self._record_tune(self._tune_from_ref(found.piece))
            piece = await self._open_piece(composer, PieceKey(name=found.piece.name, run_id=found.piece.run_id))
            if piece.status == "ready":
                return piece

        started = await composer.execute_operation(
            ComposerService.start_piece,
            StartPieceInput(grade=grade, keep_days=PIECE_KEEP_DAYS),
            schedule_to_close_timeout=NEXUS_TIMEOUT,
        )
        tune = self._record_tune(self._tune_from_ref(started))
        return PieceView(name=tune.name, run_id=tune.run_id, grade=grade, status=tune.status, created_at=tune.created_at)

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

    @staticmethod
    def _tune_from_ref(ref: PieceRef) -> Tune:
        return Tune(
            name=ref.name, run_id=ref.run_id, grade=ref.grade, created_at=ref.created_at, status=ref.status, title=ref.title
        )

    def _record_tune(self, tune: Tune) -> Tune:
        """Puts the piece at the top of the user's list (once), stamped with when it was given."""
        tune = tune.model_copy(update={"shown_at": workflow.now()})
        others = [t for t in self._state.tunes if (t.name, t.run_id) != (tune.name, tune.run_id)]
        self._state.tunes = [tune, *others][:MAX_TUNES]
        return tune

    async def _open_piece(self, composer: workflow.NexusClient[ComposerService], key: PieceKey) -> PieceView:
        """Fetches a piece through Nexus and refreshes its index entry; the MusicXML isn't kept."""
        result = await composer.execute_operation(
            ComposerService.get_piece, GetPieceInput(name=key.name, run_id=key.run_id), schedule_to_close_timeout=NEXUS_TIMEOUT
        )
        tune = next((t for t in self._state.tunes if (t.name, t.run_id) == (key.name, key.run_id)), None)
        piece = result.piece
        if piece is None:
            if tune is None:
                raise ApplicationError("That piece has expired and is no longer available", type="PieceExpired")
            tune.status = "expired"
            return PieceView(
                name=tune.name, run_id=tune.run_id, grade=tune.grade, status="expired", created_at=tune.created_at,
                expires_at=tune.expires_at, title=tune.title, error="This piece has expired and is no longer available.",
            )
        expires_at = piece.expires_at
        # Pieces returned before this patch weren't kept or moved up; replay them that way.
        if piece.status == "ready" and workflow.patched("keep-played-pieces"):
            kept_until = await self._keep_piece(composer, key)
            if kept_until is not None:
                expires_at = max(expires_at, kept_until)
            tune = self._record_tune(
                tune or Tune(name=key.name, run_id=key.run_id, grade=piece.grade, created_at=piece.created_at)
            )
        if tune is not None:
            self._refresh_tune(tune, piece)
            tune.expires_at = expires_at
        info = piece.info
        return PieceView(
            name=key.name,
            run_id=key.run_id,
            grade=piece.grade,
            status=piece.status,
            created_at=piece.created_at,
            expires_at=expires_at,
            title=info.title if info else None,
            time_signature=info.time_signature if info else None,
            bars=info.bars if info else None,
            musicxml=piece.musicxml,
            error=piece.error,
        )

    async def _keep_piece(self, composer: workflow.NexusClient[ComposerService], key: PieceKey) -> datetime | None:
        """Asks the composer to keep a piece for another PIECE_KEEP_DAYS; when it will now expire, or
        None if it couldn't be kept. A failure here never stops the user playing the piece."""
        try:
            result = await composer.execute_operation(
                ComposerService.keep_piece,
                KeepPieceInput(name=key.name, run_id=key.run_id, keep_days=PIECE_KEEP_DAYS),
                schedule_to_close_timeout=NEXUS_TIMEOUT,
            )
        except NexusOperationError as err:
            workflow.logger.warning("Couldn't keep piece %s: %s", key.name, err)
            return None
        # The composer works the expiry out from its own clock: this is the same to within moments.
        return workflow.now() + timedelta(days=PIECE_KEEP_DAYS) if result.kept else None

    @staticmethod
    def _refresh_tune(tune: Tune, piece: PieceResult) -> None:
        tune.status = piece.status
        tune.expires_at = piece.expires_at
        if piece.info is not None:
            tune.title = piece.info.title
            tune.time_signature = piece.info.time_signature
            tune.bars = piece.info.bars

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
