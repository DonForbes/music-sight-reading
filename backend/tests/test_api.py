"""Sign-in through the REST API, against the time-skipping Temporal test server."""

from collections.abc import AsyncIterator

import time

import httpx
import pytest
from itsdangerous import TimestampSigner
from itsdangerous.encoding import base64_encode, int_to_bytes
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment

from sight_reading.api import app, config
from sight_reading.config import Config
from sight_reading.ratelimit import RateLimiter
from sight_reading.temporal import TASK_QUEUE, create_worker, google_workflow_id_for, workflow_id_for
from sight_reading.workflows import MAX_FAILED_LOGINS


@pytest.fixture
async def env() -> AsyncIterator[WorkflowEnvironment]:
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        yield env


@pytest.fixture
async def api(env: WorkflowEnvironment) -> AsyncIterator[httpx.AsyncClient]:
    """An API client (with its own cookie jar) talking to the app without its lifespan."""
    app.state.client = env.client
    app.state.login_limiter = RateLimiter(attempts=0, window_seconds=60)
    async with create_worker(env.client, task_queue=TASK_QUEUE):
        async with new_browser() as client:
            yield client


def new_browser() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def sign_in(client: httpx.AsyncClient, user: str, password: str) -> httpx.Response:
    return await client.post("/api/auth/password", json={"userName": user, "password": password})


async def test_new_username_registers_and_signs_in(api: httpx.AsyncClient) -> None:
    assert (await api.get("/api/me")).status_code == 401

    response = await sign_in(api, "Nadia  Boulanger", "secret")
    assert response.status_code == 200
    assert response.json()["userName"] == "Nadia Boulanger"
    me = await api.get("/api/me")
    assert me.status_code == 200 and me.json()["userName"] == "Nadia Boulanger"
    assert (await api.post("/api/me/tests")).status_code == 200
    assert (await api.post("/api/me/tests", json={"utcOffsetMinutes": -300})).status_code == 200
    assert (await api.post("/api/me/tests", json={"utcOffsetMinutes": 5000})).status_code == 422
    summary = await api.get("/api/me/summary")
    assert summary.status_code == 200
    nothing = {"tests": 0, "questionsAnswered": 0, "accuracy": 0.0, "averageTimeMs": 0.0}
    assert summary.json() == {
        "notes": nothing, "keys": nothing,
        "sightReading": {"submissions": 0, "averageScore": 0.0, "bestScore": 0.0},
        "currentStreak": 0, "maxStreak": 0, "lastPlayedOn": None,
    }

    await api.post("/api/auth/logout")
    assert (await api.get("/api/me")).status_code == 401


async def test_returning_user_needs_the_same_password(api: httpx.AsyncClient) -> None:
    await sign_in(api, "offenbach", "secret")
    async with new_browser() as other:
        assert (await sign_in(other, "OFFENBACH", "wrong")).status_code == 401
        assert (await other.get("/api/me")).status_code == 401
        response = await sign_in(other, "OFFENBACH", "secret")
        assert response.status_code == 200 and response.json()["returningUser"]


async def test_repeated_wrong_passwords_lock_the_account(api: httpx.AsyncClient) -> None:
    await sign_in(api, "purcell", "secret")
    for _ in range(MAX_FAILED_LOGINS - 1):
        assert (await sign_in(api, "purcell", "nope!")).status_code == 401
    assert (await sign_in(api, "purcell", "nope!")).status_code == 423
    assert (await sign_in(api, "purcell", "secret")).status_code == 423


async def test_password_sign_in_remembers_the_username_for_30_days(api: httpx.AsyncClient) -> None:
    response = await sign_in(api, "Clara  Schumann", "secret")
    cookie = response.headers["set-cookie"].split(", sight_reading_session")[0]
    assert cookie.startswith("sight_reading_username=Clara%20Schumann;")
    assert "Max-Age=2592000" in cookie and "SameSite=lax" in cookie and "HttpOnly" not in cookie

    # Refreshed on every sign-in, and kept on sign-out.
    assert "sight_reading_username=" in (await sign_in(api, "clara schumann", "secret")).headers["set-cookie"]
    await api.post("/api/auth/logout")
    assert api.cookies["sight_reading_username"] == "clara%20schumann"

    # Not set for a failed sign-in or a guest.
    async with new_browser() as other:
        assert (await sign_in(other, "clara schumann", "wrong")).status_code == 401
        await guest_sign_in(other)
        assert "sight_reading_username" not in other.cookies


@pytest.mark.parametrize(
    ("user", "password"),
    [
        ("rameau", "1234"),
        ("", "secret"),
        ("a@b", "secret"),
        ("x" * 51, "secret"),
        ("guest-0123456789abcdef0123456789abcdef", "secret"),
        ("Guest  abc", "secret"),
    ],
)
async def test_invalid_credentials_are_rejected(api: httpx.AsyncClient, user: str, password: str) -> None:
    assert (await sign_in(api, user, password)).status_code == 422


async def test_sign_in_attempts_are_rate_limited(api: httpx.AsyncClient) -> None:
    app.state.login_limiter = RateLimiter(attempts=2, window_seconds=60)
    assert (await sign_in(api, "satie", "secret")).status_code == 200
    assert (await sign_in(api, "satie", "wrong")).status_code == 401
    response = await sign_in(api, "satie", "secret")
    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


GUEST_DEVICE = "0123456789abcdef0123456789abcdef"


async def guest_sign_in(client: httpx.AsyncClient, device_id: str = GUEST_DEVICE) -> httpx.Response:
    return await client.post("/api/auth/guest", json={"deviceId": device_id})


async def test_guest_signs_in_by_device(api: httpx.AsyncClient, env: WorkflowEnvironment) -> None:
    response = await guest_sign_in(api)
    assert response.status_code == 200
    body = response.json()
    assert body["guest"] and body["userName"] == "Guest"
    assert body["userId"] == f"sight-reading-guest-{GUEST_DEVICE}"
    assert body["settings"]["historyRetentionDays"] == 2

    # Guests cannot change how long their history is kept.
    settings = body["settings"] | {"historyRetentionDays": 90, "numQuestions": 5}
    saved = (await api.put("/api/me/settings", json=settings)).json()
    assert saved["historyRetentionDays"] == 2 and saved["numQuestions"] == 5

    # The same device comes back to the same account; another device gets its own.
    async with new_browser() as same_device:
        again = (await guest_sign_in(same_device)).json()
        assert again["returningUser"] and again["settings"]["numQuestions"] == 5
    async with new_browser() as other_device:
        other = (await guest_sign_in(other_device, "f" * 32)).json()
        assert other["userId"] != body["userId"] and other["settings"]["numQuestions"] == 10


@pytest.mark.parametrize("device_id", ["", "abc", "0123456789ABCDEF0123456789ABCDEF", "g" * 32, "0" * 33])
async def test_invalid_guest_device_ids_are_rejected(api: httpx.AsyncClient, device_id: str) -> None:
    assert (await guest_sign_in(api, device_id)).status_code == 422


async def test_guest_sign_in_is_rate_limited(api: httpx.AsyncClient) -> None:
    app.state.login_limiter = RateLimiter(attempts=1, window_seconds=60)
    assert (await guest_sign_in(api)).status_code == 200
    assert (await guest_sign_in(api)).status_code == 429


SESSION_COOKIE = "sight_reading_session"


async def test_session_expires_after_its_max_age_even_if_the_browser_keeps_it(
    api: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await sign_in(api, "tallis", "secret")
    max_age = config.session_max_age_hours * 60 * 60

    # The client still sends the cookie; only the server's clock moves on.
    monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda _: int(time.time()) + max_age - 5)
    assert (await api.get("/api/me")).status_code == 200
    monkeypatch.setattr(TimestampSigner, "get_timestamp", lambda _: int(time.time()) + max_age + 1)
    assert (await api.get("/api/me")).status_code == 401


async def test_edited_session_cookie_is_rejected(api: httpx.AsyncClient) -> None:
    await sign_in(api, "byrd", "secret")
    payload, _, signature = api.cookies[SESSION_COOKIE].rsplit(".", 2)
    # Claim the cookie was issued an hour from now, to stretch its life.
    later = base64_encode(int_to_bytes(int(time.time()) + 3600)).decode()
    api.cookies.set(SESSION_COOKIE, f"{payload}.{later}.{signature}")
    assert (await api.get("/api/me")).status_code == 401


async def test_google_is_offered_only_when_configured(api: httpx.AsyncClient) -> None:
    assert (await api.get("/api/auth/config")).json() == {"googleEnabled": False, "minPasswordLength": 5}
    assert (await api.get("/api/auth/google/login")).status_code == 404


def test_google_workflow_id_hides_the_email() -> None:
    workflow_id = google_workflow_id_for("Clara@Example.com", "key")
    assert workflow_id == google_workflow_id_for("clara@example.com", "key")
    assert workflow_id != google_workflow_id_for("clara@example.com", "other key")
    assert "clara" not in workflow_id and "example" not in workflow_id
    # 128 bits of the HMAC in lower-case base32.
    digest = workflow_id.rpartition("@")[2]
    assert len(digest) == 26 and set(digest) <= set("abcdefghijklmnopqrstuvwxyz234567")
    # Usernames cannot contain "@", so no username maps onto a Google account.
    assert "@" in workflow_id.removeprefix(workflow_id_for(""))


def test_sessions_last_24_hours_by_default() -> None:
    assert Config.from_env({}).session_max_age_hours == 24


def test_google_needs_the_id_secret() -> None:
    env = {"GOOGLE_CLIENT_ID": "id", "GOOGLE_CLIENT_SECRET": "secret"}
    assert not Config.from_env(env).google_enabled
    assert Config.from_env(env | {"GOOGLE_ID_SECRET": "key"}).google_enabled

