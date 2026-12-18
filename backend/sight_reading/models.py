"""Data models shared by the workflow and the REST API.

Everything here travels through Temporal payloads (via the Pydantic data
converter) and is also returned as JSON by the REST API, so field names are
serialised in camelCase for the TypeScript UI.
"""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class Scope(StrEnum):
    BASS_TREBLE = "bass_treble"
    BASS = "bass"
    TREBLE = "treble"
    ALTO = "alto"
    TENOR = "tenor"
    GREAT_OCTAVE = "great_octave"
    SMALL_OCTAVE = "small_octave"
    ONE_LINED_OCTAVE = "one_lined_octave"
    TWO_LINED_OCTAVE = "two_lined_octave"
    ALL = "all"


class Strictness(StrEnum):
    """How closely a played sight-reading piece must match the score to score well. The UI applies it
    (see ui/src/listen/score.ts): a performance scoring about 90% on very lenient scores about 60%
    on expert."""

    VERY_LENIENT = "very_lenient"
    LENIENT = "lenient"
    STANDARD = "standard"
    STRICT = "strict"
    EXPERT = "expert"


Letter = Literal["A", "B", "C", "D", "E", "F", "G"]
Accidental = Literal["natural", "sharp", "flat"]
Clef = Literal["treble", "bass", "alto", "tenor"]


class Settings(ApiModel):
    num_questions: int = Field(default=10, ge=3, le=20)
    scope: Scope = Scope.BASS_TREBLE
    include_sharps: bool = False
    include_flats: bool = False
    # Random sharps, flats and naturals drawn beside some notes, on top of any key signature.
    include_accidentals: bool = False
    question_timeout_seconds: int = Field(default=300, ge=180, le=1000)
    history_retention_days: int = Field(default=30, ge=1, le=90)
    grade_level: int = Field(default=5, ge=1, le=8)
    # Notes played on an instrument must be in the written octave, not just have the right name.
    require_octave: bool = True
    # How strictly a sight-reading piece the app listened to is scored.
    scoring_strictness: Strictness = Strictness.STANDARD


class Note(ApiModel):
    letter: Letter
    accidental: Accidental = "natural"
    octave: int  # scientific pitch notation: middle C is C4
    clef: Clef
    # The sign drawn beside the note, which overrides the key signature; None for no sign.
    shown_accidental: Accidental | None = None


class KeySignature(ApiModel):
    tonic: Letter
    tonic_accidental: Accidental = "natural"
    mode: Literal["major", "minor"]
    fifths: int  # sharps when positive, flats when negative (as in MusicXML)


# The piano's range, A0 to C8, as MIDI note numbers (middle C is 60).
LOWEST_MIDI = 21
HIGHEST_MIDI = 108


class Answer(ApiModel):
    letter: Letter
    accidental: Accidental = "natural"
    # Set when the note was played on an instrument and heard through the microphone; it is then
    # marked by pitch, so enharmonic spellings (F♯/G♭) both count.
    played_midi: int | None = Field(default=None, ge=LOWEST_MIDI, le=HIGHEST_MIDI)


class AnsweredQuestion(ApiModel):
    index: int
    note: Note
    answer: Answer
    correct: bool
    elapsed_ms: int


class ActiveTest(ApiModel):
    test_id: str
    started_at: datetime
    notes: list[Note]
    key_signature: KeySignature | None = None
    answers: list[AnsweredQuestion] = []
    # The player's time zone when the test started, so streaks follow their local days.
    utc_offset_minutes: int = 0


class TestOutcome(StrEnum):
    COMPLETED = "completed"
    TIMED_OUT = "timed_out"
    ABANDONED = "abandoned"


class TestResult(ApiModel):
    test_id: str
    started_at: datetime
    completed_at: datetime
    outcome: TestOutcome
    total_questions: int
    questions: list[AnsweredQuestion]
    accuracy: float  # 0..1 over the answered questions
    average_time_ms: float
    recorded: bool  # False when the test was discarded (one answer or fewer)


class Granularity(StrEnum):
    TEST = "test"
    DAY = "day"
    WEEK = "week"


class HistoryEntry(ApiModel):
    """A single test, or a day/week of tests rolled up on continue-as-new.

    Raw counts are kept rather than averages so entries can be re-aggregated
    without losing precision.
    """

    period_start: datetime
    granularity: Granularity
    tests: int
    questions_answered: int
    correct: int
    total_time_ms: int

    @property
    def accuracy(self) -> float:
        return self.correct / self.questions_answered if self.questions_answered else 0.0

    @property
    def average_time_ms(self) -> float:
        return self.total_time_ms / self.questions_answered if self.questions_answered else 0.0


class HistoryPoint(ApiModel):
    period_start: datetime
    granularity: Granularity
    tests: int
    questions_answered: int
    accuracy: float
    average_time_ms: float


class PracticeSummary(ApiModel):
    """Running totals over every recorded test, plus the daily practice streak.

    Raw counts are kept rather than averages, as for HistoryEntry. Streaks count days in the
    player's local time zone, taken from their most recent test.
    """

    tests: int = 0
    questions_answered: int = 0
    correct: int = 0
    total_time_ms: int = 0
    current_streak: int = 0
    max_streak: int = 0
    last_played_on: date | None = None
    utc_offset_minutes: int = 0


class PracticeStreak(ApiModel):
    """Consecutive local days with some practice: a recorded Name the Note or Name the Key test, or
    a submitted sight-reading score. Days follow the player's time zone at their latest practice."""

    current_streak: int = 0
    max_streak: int = 0
    last_played_on: date | None = None
    utc_offset_minutes: int = 0


class HomeSummary(ApiModel):
    """What the home screen shows, as the workflow holds it (UserWorkflow.get_home_summary)."""

    notes: PracticeSummary
    keys: PracticeSummary
    streak: PracticeStreak
    sight_reading_submissions: int = 0
    # Scores are 0 to 1; the total gives the average.
    sight_reading_total_score: float = 0.0
    sight_reading_best_score: float = 0.0


class GameTotals(ApiModel):
    """A test game's totals: Name the Note or Name the Key."""

    tests: int
    questions_answered: int
    accuracy: float
    average_time_ms: float


class SightReadingTotals(ApiModel):
    submissions: int
    average_score: float  # 0 to 1
    best_score: float  # 0 to 1


class SummaryResponse(ApiModel):
    notes: GameTotals
    keys: GameTotals
    sight_reading: SightReadingTotals
    current_streak: int  # 0 once a whole local day has passed without any practice
    max_streak: int
    last_played_on: date | None


class Tune(ApiModel):
    """A sight-reading piece the user has been given: the index entry kept in their workflow.

    The piece itself, MusicXML included, stays in the composer's PieceWorkflow (piece-<name>, in
    the music-composer namespace). The API fetches it through Nexus each time it is opened and
    reports what it found back with the piece_opened signal. Names are reused once a piece
    expires, so the run ID identifies the exact piece.
    """

    name: str
    run_id: str
    grade: int
    created_at: datetime
    status: str = "composing"  # composing, ready, failed or expired, as last seen
    title: str | None = None
    time_signature: str | None = None
    bars: int | None = None
    expires_at: datetime | None = None
    # When the piece was given to the user.
    shown_at: datetime | None = None


class PieceRequest(ApiModel):
    """Input to UserWorkflow.request_piece, which picks a new piece for the user."""

    # Set by the API from its configuration, not by the UI: workflow code can't read it itself.
    endpoint: str


class PieceOpened(ApiModel):
    """Input to UserWorkflow.piece_opened: what the API found when it fetched one of the user's
    pieces from the composer. status "ready" means the user is about to play it."""

    name: str
    run_id: str
    status: str  # composing, ready, failed or expired
    expires_at: datetime | None = None
    title: str | None = None
    time_signature: str | None = None
    bars: int | None = None


class PieceView(ApiModel):
    """A piece as the UI sees it. musicxml is set once status is "ready"; the API fetches it from the
    composer itself, so it never passes through the user's workflow."""

    name: str
    run_id: str
    grade: int
    status: str  # composing, ready, failed or expired
    created_at: datetime
    expires_at: datetime | None = None
    title: str | None = None
    time_signature: str | None = None
    bars: int | None = None
    musicxml: str | None = None
    error: str | None = None


# ----- Name the Key -----
#
# A grand staff shows a key signature; the player taps the signature among those of their grade
# and below. A signature is shared by a major key and its relative minor, which the stave alone
# can't tell apart, so the answer is the signature (its fifths), and each button lists its keys.


class KeySignatureChoice(ApiModel):
    """One answer button: a key signature and the keys it is at the player's grade or below."""

    fifths: int  # sharps when positive, flats when negative
    keys: list[KeySignature]


class KeyQuestion(ApiModel):
    index: int
    # The key whose signature is shown; any key with the same fifths is the right answer.
    key: KeySignature


class AnsweredKeyQuestion(ApiModel):
    index: int
    key: KeySignature
    answer_fifths: int
    correct: bool
    elapsed_ms: int


class ActiveKeyTest(ApiModel):
    test_id: str
    started_at: datetime
    keys: list[KeySignature]
    answers: list[AnsweredKeyQuestion] = []
    utc_offset_minutes: int = 0


class KeyTestSession(ApiModel):
    test_id: str
    started_at: datetime
    question_timeout_seconds: int
    # The answer buttons, in the order to show them: no signature, then sharps, then flats.
    choices: list[KeySignatureChoice]
    questions: list[KeyQuestion]


class SubmitKeyAnswerRequest(ApiModel):
    test_id: str
    question_index: int
    fifths: int = Field(ge=-7, le=7)
    elapsed_ms: int = Field(ge=0)


class KeyTestResult(ApiModel):
    test_id: str
    started_at: datetime
    completed_at: datetime
    outcome: TestOutcome
    total_questions: int
    questions: list[AnsweredKeyQuestion]
    accuracy: float  # 0..1 over the answered questions
    average_time_ms: float
    recorded: bool  # False when the test was discarded (one answer or fewer)


class KeyAnswerResult(ApiModel):
    question_index: int
    correct: bool
    correct_fifths: int
    test_complete: bool
    result: KeyTestResult | None = None


class SightReadingSubmission(ApiModel):
    """Input to UserWorkflow.record_sight_reading: how the user played one of their pieces, as the
    UI scored it from listening. Scores are 0 to 1."""

    name: str = Field(pattern=r"^[a-z0-9]{3}$")
    run_id: str = Field(min_length=1, max_length=64)
    score: float = Field(ge=0, le=1)
    note_accuracy: float = Field(ge=0, le=1)
    timing_accuracy: float = Field(ge=0, le=1)
    strictness: Strictness
    # Minutes east of UTC, so the submission counts towards the streak on the player's local day.
    utc_offset_minutes: int = Field(default=0, ge=-840, le=840)


class SightReadingResult(ApiModel):
    """A scored performance of a sight-reading piece, as kept in the user's workflow."""

    recorded_at: datetime
    name: str
    run_id: str
    grade: int
    title: str | None = None
    score: float
    note_accuracy: float
    timing_accuracy: float
    strictness: Strictness


class UserState(ApiModel):
    """Everything the workflow needs to carry across continue-as-new."""

    user_name: str
    settings: Settings = Settings()
    history: list[HistoryEntry] = []
    # None for state carried over from before summaries existed; rebuilt from history.
    summary: PracticeSummary | None = None
    active_test: ActiveTest | None = None
    last_test_result: TestResult | None = None
    last_login_at: datetime | None = None
    previous_login_at: datetime | None = None
    last_activity_at: datetime | None = None
    tests_started: int = 0
    # Username-and-password accounts only; Google accounts never have a password.
    # Always a salted one-way hash (argon2id), computed by the API: the password itself never
    # reaches Temporal.
    password_hash: str | None = None
    failed_logins: int = 0
    locked_until: datetime | None = None
    # Guest accounts are tied to one device and always keep history for GUEST_HISTORY_RETENTION_DAYS.
    guest: bool = False
    # Sight-reading pieces the user has been given, newest first (at most MAX_TUNES).
    tunes: list[Tune] = []
    # Scored sight-reading performances the user submitted, oldest first (the newest
    # MAX_SIGHT_READING_RESULTS).
    sight_reading: list[SightReadingResult] = []
    # Name the Key: the test in progress, and its own history and running totals (kept apart from
    # Name the Note's, so each game's accuracy and speed are charted on their own).
    active_key_test: ActiveKeyTest | None = None
    key_history: list[HistoryEntry] = []
    key_summary: PracticeSummary = PracticeSummary()
    # The practice streak over every game. None for state saved before it existed: it then starts
    # from Name the Note's streak (summary), which was the only one.
    streak: PracticeStreak | None = None


class UserWorkflowInput(ApiModel):
    user_name: str
    state: UserState | None = None
    # Only read when state is None, i.e. when the account is first created.
    guest: bool = False
    # Test hook: force continue-as-new once history reaches this many events.
    continue_as_new_after_events: int | None = None


class LoginRequest(ApiModel):
    user_name: str


class LoginResult(ApiModel):
    user_id: str
    user_name: str
    settings: Settings
    returning_user: bool
    last_seen_at: datetime | None
    has_history: bool
    guest: bool = False


class PasswordChallenge(ApiModel):
    """What the API needs to check a password: the stored hash (None if not yet claimed)."""

    password_hash: str | None
    locked_until: datetime | None


class PasswordRegistration(ApiModel):
    user_name: str
    password_hash: str


class PasswordAttempt(ApiModel):
    user_name: str
    success: bool


class PasswordAttemptResult(ApiModel):
    login: LoginResult | None = None  # set when the attempt succeeded
    attempts_remaining: int = 0
    locked_until: datetime | None = None  # set when the account is locked


class StartTestRequest(ApiModel):
    # Minutes east of UTC, e.g. -300 for New York in winter.
    utc_offset_minutes: int = Field(default=0, ge=-840, le=840)


class TestQuestion(ApiModel):
    index: int
    note: Note


class TestSession(ApiModel):
    test_id: str
    started_at: datetime
    question_timeout_seconds: int
    include_sharps: bool
    include_flats: bool
    include_accidentals: bool = False
    # Whether a note played on an instrument must be in the written octave.
    require_octave: bool = True
    key_signature: KeySignature | None = None
    questions: list[TestQuestion]


class SubmitAnswerRequest(ApiModel):
    test_id: str
    question_index: int
    answer: Answer
    elapsed_ms: int = Field(ge=0)


class AnswerResult(ApiModel):
    question_index: int
    correct: bool
    correct_answer: Answer
    test_complete: bool
    result: TestResult | None = None


class AbandonTestRequest(ApiModel):
    test_id: str


class HistoryResponse(ApiModel):
    user_name: str
    points: list[HistoryPoint]
    # Submitted sight-reading scores, oldest first.
    sight_reading: list[SightReadingResult] = []
    # Name the Key tests, as points is for Name the Note.
    key_points: list[HistoryPoint] = []
