"""REST API used by the UI. Every endpoint maps onto an update, query or signal of UserWorkflow; opening
a sight-reading piece also calls the composer's Nexus operations directly (standalone operations).

Users sign in with a username and password, with Google, or as a guest identified by a random
device ID; either way the API then sets a signed session cookie holding their workflow ID, and every /api/me endpoint acts on that
workflow only.
"""

import asyncio
import logging
import math
import secrets
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated
from urllib.parse import quote, urlencode

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import Field
from starlette.middleware.sessions import SessionMiddleware
from temporalio.client import (
    Client,
    NexusClient,
    NexusOperationFailureError,
    WithStartWorkflowOperation,
    WorkflowHandle,
    WorkflowQueryFailedError,
    WorkflowUpdateFailedError,
)
from temporalio.common import WorkflowIDConflictPolicy
from temporalio.service import RPCError, RPCStatusCode

from .auth import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH, hash_password, verify_password
from .config import Config
from .models import (
    AbandonTestRequest,
    Answer,
    AnswerResult,
    KeyAnswerResult,
    KeyTestResult,
    KeyTestSession,
    ApiModel,
    HistoryResponse,
    LoginRequest,
    LoginResult,
    PasswordAttempt,
    PasswordRegistration,
    PieceRequest,
    PieceView,
    Settings,
    SightReadingResult,
    SightReadingSubmission,
    StartTestRequest,
    SubmitAnswerRequest,
    SubmitKeyAnswerRequest,
    SummaryResponse,
    TestResult,
    TestSession,
    Tune,
    UserWorkflowInput,
)
from .composer_service import (
    COMPOSER_NEXUS_ENDPOINT,
    PIECE_KEEP_DAYS,
    PIECE_NAME_PATTERN,
    ComposerService,
    GetPieceInput,
    KeepPieceInput,
    PieceResult,
)
from .ratelimit import RateLimiter
from .summary import summary_view
from .temporal import (
    GUEST_WORKFLOW_ID_PREFIX,
    TASK_QUEUE,
    connect,
    create_worker,
    google_workflow_id_for,
    guest_workflow_id_for,
    workflow_id_for,
)
from .workflows import LOCKOUT_DURATION, MAX_FAILED_LOGINS, UserWorkflow, opened_from

logging.basicConfig(level=logging.INFO)
log = logging.getLogger(__name__)

config = Config.from_env()
if not config.session_secret:
    log.warning("SESSION_SECRET is not set: using a random one, so sessions end when the backend restarts")
if config.google_client_id and config.google_client_secret and not config.google_id_secret:
    log.warning("GOOGLE_ID_SECRET is not set: Google sign-in is turned off")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    client = await connect()
    worker = create_worker(client)
    worker_task = asyncio.create_task(worker.run())
    app.state.client = client
    app.state.worker_task = worker_task
    try:
        yield
    finally:
        await worker.shutdown()


app = FastAPI(title="Sight Reading API", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware,
    secret_key=config.session_secret or secrets.token_urlsafe(32),
    session_cookie="sight_reading_session",
    max_age=config.session_max_age_hours * 60 * 60,
    same_site="lax",
    https_only=config.session_https_only,
)
app.state.login_limiter = RateLimiter(config.login_rate_limit_attempts, config.login_rate_limit_window_seconds)

oauth = OAuth()
if config.google_enabled:
    oauth.register(
        "google",
        client_id=config.google_client_id,
        client_secret=config.google_client_secret,
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )


def get_client(request: Request) -> Client:
    return request.app.state.client


ClientDep = Annotated[Client, Depends(get_client)]


def user_handle(client: Client, user_id: str) -> WorkflowHandle[UserWorkflow, None]:
    return client.get_workflow_handle_for(UserWorkflow.run, user_id)


def current_user(request: Request, client: ClientDep) -> WorkflowHandle[UserWorkflow, None]:
    """The signed-in user's workflow, from the session cookie."""
    workflow_id = request.session.get("workflow_id")
    if not workflow_id:
        raise HTTPException(401, "Please sign in")
    return user_handle(client, workflow_id)


UserDep = Annotated[WorkflowHandle[UserWorkflow, None], Depends(current_user)]


def start_operation(workflow_id: str, user_name: str, guest: bool = False) -> WithStartWorkflowOperation:
    """Starts the user's workflow if it is not already running."""
    return WithStartWorkflowOperation(
        UserWorkflow.run,
        UserWorkflowInput(user_name=user_name, guest=guest),
        id=workflow_id,
        id_conflict_policy=WorkflowIDConflictPolicy.USE_EXISTING,
        task_queue=TASK_QUEUE,
    )


def sign_in(request: Request, login: LoginResult) -> None:
    request.session.clear()
    request.session["workflow_id"] = login.user_id


@app.exception_handler(RPCError)
async def rpc_error_handler(request: Request, err: RPCError) -> JSONResponse:
    if err.status == RPCStatusCode.NOT_FOUND:
        # The workflow closed (history retention expired), so the session is no longer valid.
        request.session.clear()
        return JSONResponse({"detail": "Your account was closed after a period of inactivity; sign in again"}, 404)
    return JSONResponse({"detail": err.message}, 502)


@app.exception_handler(WorkflowUpdateFailedError)
async def update_failed_handler(_: Request, err: WorkflowUpdateFailedError) -> JSONResponse:
    return JSONResponse({"detail": str(err.cause)}, 409)


@app.exception_handler(WorkflowQueryFailedError)
async def query_failed_handler(_: Request, err: WorkflowQueryFailedError) -> JSONResponse:
    return JSONResponse({"detail": str(err)}, 409)


@app.get("/api/healthz")
async def healthz(request: Request) -> dict[str, str]:
    if request.app.state.worker_task.done():
        raise HTTPException(503, "Temporal worker stopped")
    return {"status": "ok"}


# ----- sign-in -----


class AuthConfig(ApiModel):
    google_enabled: bool
    min_password_length: int


@app.get("/api/auth/config")
async def auth_config() -> AuthConfig:
    """Tells the sign-in screen which options to offer."""
    return AuthConfig(google_enabled=config.google_enabled, min_password_length=MIN_PASSWORD_LENGTH)


class PasswordLoginBody(ApiModel):
    user_name: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)


def locked_error(locked_until: datetime) -> HTTPException:
    minutes = max(1, math.ceil((locked_until - datetime.now(UTC)).total_seconds() / 60))
    return HTTPException(
        423,
        f"Too many incorrect passwords: this account is locked. Try again in {minutes} minute"
        + ("s" if minutes != 1 else ""),
    )


USER_NAME_COOKIE = "sight_reading_username"
USER_NAME_COOKIE_MAX_AGE = 30 * 24 * 60 * 60


def remember_user_name(response: Response, user_name: str) -> None:
    """Lets the sign-in screen fill in the username next time; each sign-in restarts the 30 days.

    Readable by the UI (not HttpOnly) and not a credential. Kept on sign-out.
    """
    response.set_cookie(
        USER_NAME_COOKIE,
        quote(user_name, safe=""),
        max_age=USER_NAME_COOKIE_MAX_AGE,
        samesite="lax",
        secure=config.session_https_only,
    )


def check_rate_limit(request: Request) -> None:
    """Limits sign-in attempts per client IP."""
    client_ip = request.client.host if request.client else "unknown"
    retry_after = request.app.state.login_limiter.hit(client_ip)
    if retry_after is not None:
        seconds = math.ceil(retry_after)
        raise HTTPException(
            429, f"Too many sign-in attempts. Try again in {seconds} seconds", headers={"Retry-After": str(seconds)}
        )


@app.post("/api/auth/password")
async def password_login(
    body: PasswordLoginBody, request: Request, response: Response, client: ClientDep
) -> LoginResult:
    """Signs in with a username and password, creating the account if the username is new.

    The workflow holds the password's argon2id hash and counts failures; the API hashes and
    checks the password itself, so the password is never sent to Temporal.
    """
    check_rate_limit(request)

    user_name = " ".join(body.user_name.split())
    if not user_name:
        raise HTTPException(422, "Username must not be blank")
    if "@" in user_name:
        raise HTTPException(422, "Usernames cannot contain @")

    workflow_id = workflow_id_for(user_name)
    if workflow_id.startswith(GUEST_WORKFLOW_ID_PREFIX):
        raise HTTPException(422, 'Usernames cannot start with "guest-" or "guest "')
    challenge = await client.execute_update_with_start_workflow(
        UserWorkflow.password_challenge, start_workflow_operation=start_operation(workflow_id, user_name)
    )
    if challenge.locked_until is not None:
        raise locked_error(challenge.locked_until)

    handle = user_handle(client, workflow_id)
    # Hashing is deliberately slow, so keep it off the event loop.
    if challenge.password_hash is None:
        password_hash = await asyncio.to_thread(hash_password, body.password)
        login = await handle.execute_update(
            UserWorkflow.register_password, PasswordRegistration(user_name=user_name, password_hash=password_hash)
        )
    else:
        matched = await asyncio.to_thread(verify_password, challenge.password_hash, body.password)
        attempt = await handle.execute_update(
            UserWorkflow.record_password_attempt, PasswordAttempt(user_name=user_name, success=matched)
        )
        if attempt.locked_until is not None:
            raise locked_error(attempt.locked_until)
        if attempt.login is None:
            detail = "Incorrect password for that username. If you are new, choose a different username."
            if attempt.attempts_remaining <= MAX_FAILED_LOGINS // 2:
                lockout_minutes = int(LOCKOUT_DURATION.total_seconds() // 60)
                detail += (
                    f" {attempt.attempts_remaining} more incorrect attempt"
                    f"{'s' if attempt.attempts_remaining != 1 else ''} will lock the account"
                    f" for {lockout_minutes} minutes."
                )
            raise HTTPException(401, detail)
        login = attempt.login

    sign_in(request, login)
    remember_user_name(response, login.user_name)
    return login


GUEST_USER_NAME = "Guest"


class GuestLoginBody(ApiModel):
    # 128 random bits from the device, in lower-case hex. It is the guest's only credential.
    device_id: str = Field(pattern=r"^[0-9a-f]{32}$")


@app.post("/api/auth/guest")
async def guest_login(body: GuestLoginBody, request: Request, client: ClientDep) -> LoginResult:
    """Signs in as the guest for this device, creating the guest account if it is new or was forgotten."""
    check_rate_limit(request)
    login = await client.execute_update_with_start_workflow(
        UserWorkflow.login,
        LoginRequest(user_name=GUEST_USER_NAME),
        start_workflow_operation=start_operation(
            guest_workflow_id_for(body.device_id), GUEST_USER_NAME, guest=True
        ),
    )
    sign_in(request, login)
    return login


def login_error_redirect(message: str) -> RedirectResponse:
    return RedirectResponse("/?" + urlencode({"login_error": message}), 303)


@app.get("/api/auth/google/login")
async def google_login(request: Request) -> Response:
    """Sends the browser to Google; Google returns it to google_callback."""
    if not config.google_enabled:
        raise HTTPException(404, "Google sign-in is not configured")
    if config.public_base_url:
        redirect_uri = config.public_base_url + app.url_path_for("google_callback")
    else:
        redirect_uri = str(request.url_for("google_callback"))
    return await oauth.google.authorize_redirect(request, redirect_uri)


@app.get("/api/auth/google/callback", name="google_callback")
async def google_callback(request: Request, client: ClientDep) -> RedirectResponse:
    if not config.google_enabled:
        raise HTTPException(404, "Google sign-in is not configured")
    try:
        token = await oauth.google.authorize_access_token(request)
    except OAuthError as err:
        log.warning("Google sign-in failed: %s", err.description or err.error)
        return login_error_redirect("Google sign-in was cancelled or failed. Please try again.")

    info = token.get("userinfo") or {}
    email = info.get("email")
    if not email or not info.get("email_verified"):
        return login_error_redirect("Your Google account has no verified email address.")
    if config.google_allowed_emails and email.casefold() not in config.google_allowed_emails:
        return login_error_redirect(f"{email} is not allowed to use this app.")

    user_name = " ".join((info.get("name") or email.partition("@")[0]).split())[:50]
    login = await client.execute_update_with_start_workflow(
        UserWorkflow.login,
        LoginRequest(user_name=user_name),
        start_workflow_operation=start_operation(google_workflow_id_for(email, config.google_id_secret), user_name),
    )
    sign_in(request, login)
    return RedirectResponse("/", 303)


@app.post("/api/auth/logout", status_code=204)
async def logout(request: Request) -> None:
    request.session.clear()


# ----- the signed-in user's data -----


@app.get("/api/me")
async def get_me(user: UserDep) -> LoginResult:
    return await user.query(UserWorkflow.get_profile)


@app.get("/api/me/settings")
async def get_settings(user: UserDep) -> Settings:
    return await user.query(UserWorkflow.get_settings)


@app.put("/api/me/settings")
async def update_settings(settings: Settings, user: UserDep) -> Settings:
    return await user.execute_update(UserWorkflow.update_settings, settings)


@app.post("/api/me/tests")
async def start_test(user: UserDep, body: StartTestRequest | None = None) -> TestSession:
    return await user.execute_update(UserWorkflow.start_test, body or StartTestRequest())


class AnswerBody(ApiModel):
    question_index: int = Field(ge=0)
    answer: Answer
    elapsed_ms: int = Field(ge=0)


@app.post("/api/me/tests/{test_id}/answers")
async def submit_answer(test_id: str, body: AnswerBody, user: UserDep) -> AnswerResult:
    request = SubmitAnswerRequest(test_id=test_id, **body.model_dump())
    return await user.execute_update(UserWorkflow.submit_answer, request)


@app.post("/api/me/tests/{test_id}/abandon")
async def abandon_test(test_id: str, user: UserDep) -> TestResult:
    return await user.execute_update(UserWorkflow.abandon_test, AbandonTestRequest(test_id=test_id))


@app.get("/api/me/history")
async def get_history(user: UserDep) -> HistoryResponse:
    return await user.query(UserWorkflow.get_history)


@app.get("/api/me/summary")
async def get_summary(user: UserDep) -> SummaryResponse:
    return summary_view(await user.query(UserWorkflow.get_home_summary), datetime.now(UTC))


# ----- sight-reading pieces -----
#
# Pieces live in the composer's namespace, which the API never connects to: everything goes through
# the composer's Nexus endpoint. UserWorkflow keeps the user's index of pieces and its request_piece
# update picks a new one. The API fetches the pieces themselves (MusicXML included) with standalone
# Nexus operations, so no score is ever recorded in the user's workflow history, and tells the
# workflow what it found with the piece_opened signal. Polling a piece that is still composing
# writes nothing to that history.

# The UI lists the pieces shown this recently. Each time a piece is shown the composer keeps it this
# long again, so every piece listed can still be opened. Older ones stay in the user's workflow,
# so they aren't given them again, but aren't listed.
RECENT_TUNES = timedelta(days=PIECE_KEEP_DAYS)
# Each standalone call to the composer's Nexus operations; they answer in a moment.
NEXUS_TIMEOUT = timedelta(seconds=30)


def composer(client: Client) -> NexusClient[ComposerService]:
    return client.create_nexus_client(service=ComposerService, endpoint=COMPOSER_NEXUS_ENDPOINT)


async def get_piece(client: Client, tune: Tune) -> PieceResult | None:
    """The piece, with its MusicXML once it is ready; None once it has expired."""
    try:
        result = await composer(client).execute_operation(
            ComposerService.get_piece,
            GetPieceInput(name=tune.name, run_id=tune.run_id),
            id=f"get-piece-{tune.name}-{uuid.uuid4()}",
            schedule_to_close_timeout=NEXUS_TIMEOUT,
        )
    except NexusOperationFailureError as err:
        log.warning("Couldn't fetch piece %s: %s", tune.name, err)
        raise HTTPException(503, "The composer isn't answering; try again in a moment") from err
    return result.piece


async def keep_piece(client: Client, tune: Tune) -> datetime | None:
    """Asks the composer to keep a piece for another PIECE_KEEP_DAYS; when it will now expire, or
    None if it couldn't be kept. A failure here never stops the user playing the piece."""
    try:
        result = await composer(client).execute_operation(
            ComposerService.keep_piece,
            KeepPieceInput(name=tune.name, run_id=tune.run_id, keep_days=PIECE_KEEP_DAYS),
            id=f"keep-piece-{tune.name}-{uuid.uuid4()}",
            schedule_to_close_timeout=NEXUS_TIMEOUT,
        )
    except NexusOperationFailureError as err:
        log.warning("Couldn't keep piece %s: %s", tune.name, err)
        return None
    # The composer works the expiry out from its own clock: this is the same to within moments.
    return datetime.now(UTC) + timedelta(days=PIECE_KEEP_DAYS) if result.kept else None


def view_of(tune: Tune, error: str | None = None) -> PieceView:
    """A piece as the user's index last saw it, without its MusicXML."""
    return PieceView(
        name=tune.name, run_id=tune.run_id, grade=tune.grade, status=tune.status, created_at=tune.created_at,
        expires_at=tune.expires_at, title=tune.title, time_signature=tune.time_signature, bars=tune.bars, error=error,
    )


async def open_piece(client: Client, user: WorkflowHandle[UserWorkflow, None], tune: Tune) -> PieceView:
    """Fetches one of the user's pieces from the composer. A ready piece is about to be played, so it
    is kept for another week. The user's workflow hears about it when it is played or its status has
    changed, so polling a piece that is still composing leaves the workflow alone."""
    piece = await get_piece(client, tune)
    opened = opened_from(tune, piece)
    if piece is not None and piece.status == "ready":
        kept_until = await keep_piece(client, tune)
        if kept_until is not None:
            opened.expires_at = max(piece.expires_at, kept_until)
    if opened.status == "ready" or opened.status != tune.status:
        await user.signal(UserWorkflow.piece_opened, opened)
    if piece is None:
        return view_of(tune.model_copy(update={"status": "expired"}), "This piece has expired and is no longer available.")
    return PieceView(
        name=tune.name,
        run_id=tune.run_id,
        grade=piece.grade,
        status=piece.status,
        created_at=piece.created_at,
        expires_at=opened.expires_at,
        title=opened.title,
        time_signature=opened.time_signature,
        bars=opened.bars,
        musicxml=piece.musicxml,
        error=piece.error,
    )


@app.get("/api/me/tunes")
async def get_tunes(user: UserDep) -> list[Tune]:
    """The sight-reading pieces the user was last shown in the past 7 days, newest first (no MusicXML)."""
    since = datetime.now(UTC) - RECENT_TUNES
    return [t for t in await user.query(UserWorkflow.get_tunes) if (t.shown_at or t.created_at) >= since]


@app.post("/api/me/tunes/new")
async def new_tune(user: UserDep, client: ClientDep) -> PieceView:
    """A piece at the user's grade they haven't seen: from the shared cache, or newly composed.

    A new piece comes back with status "composing"; the UI then polls /api/me/tunes/open with its
    name and run ID until it is ready. While one is composing, this returns that same piece.
    """
    request = PieceRequest(endpoint=COMPOSER_NEXUS_ENDPOINT)
    tune = await user.execute_update(UserWorkflow.request_piece, request)
    if tune.status != "ready":
        return view_of(tune)
    piece = await open_piece(client, user, tune)
    if piece.status == "expired":
        # A cached piece that expired just after it was picked: the workflow now knows, so pick again.
        tune = await user.execute_update(UserWorkflow.request_piece, request)
        piece = view_of(tune) if tune.status != "ready" else await open_piece(client, user, tune)
    return piece


class OpenTuneBody(ApiModel):
    name: str = Field(pattern=PIECE_NAME_PATTERN)
    run_id: str = Field(min_length=1, max_length=64)


@app.post("/api/me/tunes/open")
async def open_tune(body: OpenTuneBody, user: UserDep, client: ClientDep) -> PieceView:
    """One of the user's pieces: its status, and its MusicXML once it is ready."""
    tunes = await user.query(UserWorkflow.get_tunes)
    tune = next((t for t in tunes if (t.name, t.run_id) == (body.name, body.run_id)), None)
    if tune is None:
        raise HTTPException(409, "That piece isn't one of yours")
    return await open_piece(client, user, tune)


@app.post("/api/me/tunes/score")
async def submit_score(body: SightReadingSubmission, user: UserDep) -> SightReadingResult:
    """Keeps a scored performance of one of the user's pieces (scored by the UI from listening)."""
    return await user.execute_update(UserWorkflow.record_sight_reading, body)


# ----- Name the Key -----


@app.post("/api/me/key-tests")
async def start_key_test(user: UserDep, body: StartTestRequest | None = None) -> KeyTestSession:
    return await user.execute_update(UserWorkflow.start_key_test, body or StartTestRequest())


class KeyAnswerBody(ApiModel):
    question_index: int = Field(ge=0)
    fifths: int = Field(ge=-7, le=7)
    elapsed_ms: int = Field(ge=0)


@app.post("/api/me/key-tests/{test_id}/answers")
async def submit_key_answer(test_id: str, body: KeyAnswerBody, user: UserDep) -> KeyAnswerResult:
    request = SubmitKeyAnswerRequest(test_id=test_id, **body.model_dump())
    return await user.execute_update(UserWorkflow.submit_key_answer, request)


@app.post("/api/me/key-tests/{test_id}/abandon")
async def abandon_key_test(test_id: str, user: UserDep) -> KeyTestResult:
    return await user.execute_update(UserWorkflow.abandon_key_test, AbandonTestRequest(test_id=test_id))
