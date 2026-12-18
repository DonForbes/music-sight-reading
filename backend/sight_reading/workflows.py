"""The long-running per-user workflow that owns all sight-reading data."""

import asyncio
from datetime import datetime, timedelta

from temporalio import workflow
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from .models import (
        AbandonTestRequest,
        ActiveKeyTest,
        ActiveTest,
        AnsweredKeyQuestion,
        AnsweredQuestion,
        AnswerResult,
        KeyAnswerResult,
        KeyQuestion,
        KeyTestResult,
        KeyTestSession,
        Granularity,
        HistoryEntry,
        HistoryResponse,
        LoginRequest,
        LoginResult,
        PasswordAttempt,
        PasswordAttemptResult,
        PasswordChallenge,
        PasswordRegistration,
        PieceOpened,
        PieceRequest,
        HomeSummary,
        PracticeSummary,
        Settings,
        SightReadingResult,
        SightReadingSubmission,
        StartTestRequest,
        SubmitAnswerRequest,
        SubmitKeyAnswerRequest,
        TestOutcome,
        TestQuestion,
        TestResult,
        TestSession,
        Tune,
        UserState,
        UserWorkflowInput,
    )
    from .keys import GRADE_KEYS_PATCH, key_choices, pick_key_questions, pick_key_signature
    from .notes import answer_for, is_correct, pick_notes, recorded_answer
    from .composer_service import (
        PIECE_KEEP_DAYS,
        ComposerService,
        FindPieceInput,
        GetPieceInput,
        PieceKey,
        PieceRef,
        PieceResult,
        StartPieceInput,
    )
    from .summary import (
        record_practice_day,
        record_test,
        streak_from,
        summarise,
        summary_from_history,
        to_points,
    )

RETURNING_USER_WINDOW = timedelta(days=40)
# Consecutive wrong passwords that lock an account, and for how long.
MAX_FAILED_LOGINS = 10
LOCKOUT_DURATION = timedelta(minutes=10)
# Guests can't change this: a guest who stops playing for two days is forgotten.
GUEST_HISTORY_RETENTION_DAYS = 2
# Sight-reading pieces remembered per user, so they aren't given the same one twice; the UI lists
# those shown in the last PIECE_KEEP_DAYS.
MAX_TUNES = 50
# Submitted sight-reading scores kept for the progress chart; the oldest go first.
MAX_SIGHT_READING_RESULTS = 500
# Each call to the composer's Nexus operations; they answer in a moment.
NEXUS_TIMEOUT = timedelta(seconds=30)


def opened_from(key: PieceKey | Tune, piece: PieceResult | None) -> PieceOpened:
    """What the composer's get_piece said about a piece, as piece_opened takes it; None means it has
    expired. The MusicXML is left out."""
    if piece is None:
        return PieceOpened(name=key.name, run_id=key.run_id, status="expired")
    info = piece.info
    return PieceOpened(
        name=key.name,
        run_id=key.run_id,
        status=piece.status,
        expires_at=piece.expires_at,
        title=info.title if info else None,
        time_signature=info.time_signature if info else None,
        bars=info.bars if info else None,
    )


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
        if self._state.streak is None:
            self._state.streak = streak_from(self._state.summary)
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
                self._state.key_history = summarise(self._state.key_history)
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
            if self._state.active_key_test is not None:
                workflow.logger.info("Question timed out, closing Name the Key test")
                self._finish_key_test(TestOutcome.TIMED_OUT)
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
        # Tests started before this patch picked accidentals at random; replay them that way. Those
        # started before GRADE_KEYS_PATCH picked from the old scales per grade, so they replay with them.
        key = (
            pick_key_signature(settings, rng, legacy=not workflow.patched(GRADE_KEYS_PATCH))
            if workflow.patched("key-signatures")
            else None
        )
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

    # ----- Name the Key -----

    @workflow.update
    def start_key_test(self, request: StartTestRequest | None = None) -> KeyTestSession:
        """A Name the Key test at the user's grade, as long as their number of questions."""
        if self._state.active_key_test is not None:
            self._finish_key_test(TestOutcome.ABANDONED)
        settings = self._state.settings
        self._state.tests_started += 1
        test = ActiveKeyTest(
            test_id=f"key-test-{self._state.tests_started}",
            started_at=workflow.now(),
            keys=pick_key_questions(settings, workflow.random()),
            utc_offset_minutes=request.utc_offset_minutes if request else 0,
        )
        self._state.active_key_test = test
        self._touch()
        return KeyTestSession(
            test_id=test.test_id,
            started_at=test.started_at,
            question_timeout_seconds=settings.question_timeout_seconds,
            choices=key_choices(settings.grade_level),
            questions=[KeyQuestion(index=i, key=key) for i, key in enumerate(test.keys)],
        )

    @workflow.update
    def submit_key_answer(self, request: SubmitKeyAnswerRequest) -> KeyAnswerResult:
        test = self._require_active_key_test(request.test_id)
        key = test.keys[request.question_index]
        timeout_ms = self._state.settings.question_timeout_seconds * 1000
        correct = request.fifths == key.fifths
        test.answers.append(
            AnsweredKeyQuestion(
                index=request.question_index,
                key=key,
                answer_fifths=request.fifths,
                correct=correct,
                elapsed_ms=min(request.elapsed_ms, timeout_ms),
            )
        )
        self._touch()
        complete = len(test.answers) == len(test.keys)
        return KeyAnswerResult(
            question_index=request.question_index,
            correct=correct,
            correct_fifths=key.fifths,
            test_complete=complete,
            result=self._finish_key_test(TestOutcome.COMPLETED) if complete else None,
        )

    @submit_key_answer.validator
    def _validate_submit_key_answer(self, request: SubmitKeyAnswerRequest) -> None:
        test = self._require_active_key_test(request.test_id)
        if request.question_index != len(test.answers):
            raise ApplicationError(
                f"Expected an answer to question {len(test.answers)}, got {request.question_index}",
                type="OutOfOrderAnswer",
            )

    @workflow.update
    def abandon_key_test(self, request: AbandonTestRequest) -> KeyTestResult:
        self._require_active_key_test(request.test_id)
        self._touch()
        return self._finish_key_test(TestOutcome.ABANDONED)

    @abandon_key_test.validator
    def _validate_abandon_key_test(self, request: AbandonTestRequest) -> None:
        self._require_active_key_test(request.test_id)

    @workflow.update
    def abandon_test(self, request: AbandonTestRequest) -> TestResult:
        self._require_active_test(request.test_id)
        self._touch()
        return self._finish_test(TestOutcome.ABANDONED)

    @abandon_test.validator
    def _validate_abandon_test(self, request: AbandonTestRequest) -> None:
        self._require_active_test(request.test_id)

    @workflow.update
    async def request_piece(self, request: PieceRequest) -> Tune:
        """Picks a new sight-reading piece for the user and returns its index entry, never the MusicXML.

        It is the piece still being composed for the user if there is one, else a ready piece at
        their grade from the shared cache that they haven't seen, else a newly started one.

        Every piece lives in the composer's namespace and is reached through Nexus. The API fetches
        the piece itself (MusicXML included) with a standalone Nexus operation and reports back with
        piece_opened, so no score is ever recorded in this workflow's history.
        """
        composer = workflow.create_nexus_client(service=ComposerService, endpoint=request.endpoint)
        self._touch()

        latest = self._state.tunes[0] if self._state.tunes else None
        if latest is not None and latest.status == "composing":
            # Is it still on its way? Metadata only: the score stays out of this workflow's history.
            result = await composer.execute_operation(
                ComposerService.get_piece,
                GetPieceInput(name=latest.name, run_id=latest.run_id, include_musicxml=False),
                schedule_to_close_timeout=NEXUS_TIMEOUT,
            )
            # Other handlers may have changed the list while this waited, so look the piece up again.
            tune = self._find_tune(latest.name, latest.run_id)
            if tune is not None:
                self._apply(tune, opened_from(latest, result.piece))
                if tune.status in ("composing", "ready"):
                    return tune

        grade = self._state.settings.grade_level
        seen = [PieceKey(name=t.name, run_id=t.run_id) for t in self._state.tunes]
        found = await composer.execute_operation(
            ComposerService.find_piece, FindPieceInput(grade=grade, exclude=seen), schedule_to_close_timeout=NEXUS_TIMEOUT
        )
        if found.piece is not None:
            return self._record_tune(self._tune_from_ref(found.piece))

        started = await composer.execute_operation(
            ComposerService.start_piece,
            StartPieceInput(grade=grade, keep_days=PIECE_KEEP_DAYS),
            schedule_to_close_timeout=NEXUS_TIMEOUT,
        )
        return self._record_tune(self._tune_from_ref(started))

    @workflow.update
    def record_sight_reading(self, submission: SightReadingSubmission) -> SightReadingResult:
        """Keeps a scored performance of one of the user's pieces, for their progress chart."""
        tune = self._find_tune(submission.name, submission.run_id)
        assert tune is not None  # Checked by the validator.
        result = SightReadingResult(
            recorded_at=workflow.now(),
            name=tune.name,
            run_id=tune.run_id,
            grade=tune.grade,
            title=tune.title,
            score=submission.score,
            note_accuracy=submission.note_accuracy,
            timing_accuracy=submission.timing_accuracy,
            strictness=submission.strictness,
        )
        self._state.sight_reading = [*self._state.sight_reading, result][-MAX_SIGHT_READING_RESULTS:]
        # Submitting a score counts as a day's practice; listening without submitting doesn't.
        self._record_practice(result.recorded_at, submission.utc_offset_minutes)
        self._touch()
        return result

    @record_sight_reading.validator
    def _validate_record_sight_reading(self, submission: SightReadingSubmission) -> None:
        if self._find_tune(submission.name, submission.run_id) is None:
            raise ApplicationError("That piece isn't one of yours", type="UnknownPiece")

    # ----- signals -----

    @workflow.signal
    def piece_opened(self, opened: PieceOpened) -> None:
        """The API fetched one of the user's pieces from the composer: refresh its index entry. When it
        is ready the user is about to play it, so it also goes to the top of their list."""
        tune = self._find_tune(opened.name, opened.run_id)
        if tune is None:
            return  # Not one of the user's pieces; the API checks before it fetches.
        self._apply(tune, opened)
        if opened.status == "ready":
            self._record_tune(tune)
        self._touch()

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
        return HistoryResponse(
            user_name=self._state.user_name,
            points=to_points(self._state.history),
            sight_reading=self._state.sight_reading,
            key_points=to_points(self._state.key_history),
        )

    @workflow.query
    def get_summary(self) -> PracticeSummary:
        """Name the Note's raw totals; the API judges whether a streak is still alive against the real
        clock."""
        assert self._state.summary is not None
        return self._state.summary

    @workflow.query
    def get_home_summary(self) -> HomeSummary:
        """Each game's raw totals and the streak over every game, for the home screen."""
        assert self._state.summary is not None and self._state.streak is not None
        scores = [r.score for r in self._state.sight_reading]
        return HomeSummary(
            notes=self._state.summary,
            keys=self._state.key_summary,
            streak=self._state.streak,
            sight_reading_submissions=len(scores),
            sight_reading_total_score=sum(scores),
            sight_reading_best_score=max(scores, default=0.0),
        )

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

    def _find_tune(self, name: str, run_id: str) -> Tune | None:
        return next((t for t in self._state.tunes if (t.name, t.run_id) == (name, run_id)), None)

    @staticmethod
    def _apply(tune: Tune, opened: PieceOpened) -> None:
        tune.status = opened.status
        if opened.expires_at is not None:
            tune.expires_at = opened.expires_at
        if opened.title is not None:
            tune.title = opened.title
            tune.time_signature = opened.time_signature
            tune.bars = opened.bars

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
            has_history=bool(self._state.history or self._state.key_history or self._state.sight_reading),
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
        if self._state.active_test is not None or self._state.active_key_test is not None:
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

    def _record_practice(self, at: datetime, utc_offset_minutes: int) -> None:
        """Counts a day's practice in any game towards the streak over every game."""
        assert self._state.streak is not None
        record_practice_day(self._state.streak, at, utc_offset_minutes)

    def _require_active_key_test(self, test_id: str) -> ActiveKeyTest:
        test = self._state.active_key_test
        if test is None or test.test_id != test_id:
            raise ApplicationError(f"Test {test_id} is not in progress", type="TestNotActive")
        return test

    def _finish_key_test(self, outcome: TestOutcome) -> KeyTestResult:
        """Closes the Name the Key test and, unless it said nothing useful, records it in key_history."""
        test = self._state.active_key_test
        assert test is not None
        answers = test.answers
        answered = len(answers)
        correct = sum(a.correct for a in answers)
        total_time_ms = sum(a.elapsed_ms for a in answers)
        # As for Name the Note: a test cut short with one answer or fewer is dropped.
        recorded = outcome == TestOutcome.COMPLETED or answered > 1
        if recorded:
            self._state.key_history.append(
                HistoryEntry(
                    period_start=test.started_at,
                    granularity=Granularity.TEST,
                    tests=1,
                    questions_answered=answered,
                    correct=correct,
                    total_time_ms=total_time_ms,
                )
            )
            record_test(
                self._state.key_summary, test.started_at, test.utc_offset_minutes, answered, correct, total_time_ms
            )
            self._record_practice(test.started_at, test.utc_offset_minutes)
        self._state.active_key_test = None
        return KeyTestResult(
            test_id=test.test_id,
            started_at=test.started_at,
            completed_at=workflow.now(),
            outcome=outcome,
            total_questions=len(test.keys),
            questions=answers,
            accuracy=correct / answered if answered else 0.0,
            average_time_ms=total_time_ms / answered if answered else 0.0,
            recorded=recorded,
        )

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
            self._record_practice(test.started_at, test.utc_offset_minutes)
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
