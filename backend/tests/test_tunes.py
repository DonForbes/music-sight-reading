"""Sight-reading pieces: UserWorkflow's tune list, child PieceWorkflows and the shared cache.

fake_composer.FakePieceWorkflow stands in for the composer (composer/).
"""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from temporalio.client import Client, WorkflowExecutionStatus, WorkflowHandle
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from sight_reading.api import app
from sight_reading.models import ComposeTuneRequest, Tune, UserWorkflowInput
from fake_composer import MUSICXML, FakePieceWorkflow
from sight_reading.pieces import COMPOSER_TASK_QUEUE, piece_workflow_id
from sight_reading.ratelimit import RateLimiter
from sight_reading.temporal import TASK_QUEUE, create_worker
from sight_reading.workflows import MAX_TUNES, UserWorkflow

def composer_worker(client: Client) -> Worker:
    return Worker(client, task_queue=COMPOSER_TASK_QUEUE, workflows=[FakePieceWorkflow])


# ----- UserWorkflow on the time-skipping test server -----


@pytest.fixture
async def env() -> AsyncIterator[WorkflowEnvironment]:
    async with await WorkflowEnvironment.start_time_skipping(data_converter=pydantic_data_converter) as env:
        yield env


async def start_user(client: Client, name: str) -> WorkflowHandle:
    return await client.start_workflow(
        UserWorkflow.run, UserWorkflowInput(user_name=name), id=f"user-{name}-{uuid.uuid4()}", task_queue=TASK_QUEUE
    )


async def test_composed_piece_outlives_the_user_workflow(env: WorkflowEnvironment) -> None:
    client = env.client
    async with create_worker(client), composer_worker(client):
        user = await start_user(client, "clara")
        tune = await user.execute_update(
            UserWorkflow.compose_tune, ComposeTuneRequest(grade=3, task_queue=COMPOSER_TASK_QUEUE)
        )
        assert tune.grade == 3 and tune.shown_at is not None
        assert [t.name for t in await user.query(UserWorkflow.get_tunes)] == [tune.name]

        piece = client.get_workflow_handle(piece_workflow_id(tune.name))
        description = await piece.describe()
        assert (description.parent_id, description.run_id) == (user.id, tune.run_id)

        # Abandoned, not closed with its parent: the piece stays in the shared cache.
        await user.terminate("test")
        assert (await piece.describe()).status == WorkflowExecutionStatus.RUNNING


async def test_tunes_are_newest_first_without_repeats_and_capped(env: WorkflowEnvironment) -> None:
    async with create_worker(env.client):
        user = await start_user(env.client, "robert")
        base = datetime(2026, 1, 1, tzinfo=UTC)
        for i in range(MAX_TUNES + 5):
            await user.execute_update(UserWorkflow.add_tune, Tune(name=f"{i:03d}", run_id=f"run-{i}", grade=1, created_at=base))
        await user.execute_update(UserWorkflow.add_tune, Tune(name="004", run_id="run-4", grade=1, created_at=base))

        tunes = await user.query(UserWorkflow.get_tunes)
        assert len(tunes) == MAX_TUNES
        assert [t.name for t in tunes[:3]] == ["004", "054", "053"]
        assert sum(t.name == "004" for t in tunes) == 1


# ----- the REST API on a local dev server, which supports workflow listing -----


@pytest.fixture
async def local_client() -> AsyncIterator[Client]:
    async with await WorkflowEnvironment.start_local(data_converter=pydantic_data_converter) as env:
        async with create_worker(env.client), composer_worker(env.client):
            yield env.client


@pytest.fixture
async def browser(local_client: Client) -> AsyncIterator[httpx.AsyncClient]:
    app.state.client = local_client
    app.state.login_limiter = RateLimiter(attempts=0, window_seconds=60)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        yield client


async def sign_in(client: httpx.AsyncClient, user: str) -> None:
    response = await client.post("/api/auth/password", json={"userName": user, "password": "secret"})
    assert response.status_code == 200


async def wait_until_listed_ready(client: Client, name: str) -> None:
    """Workflow listings are eventually consistent: wait for the piece's memo to show it ready."""
    for _ in range(100):
        async for execution in client.list_workflows(f"WorkflowId = '{piece_workflow_id(name)}'"):
            if (await execution.memo()).get("status") == "ready":
                return
        await asyncio.sleep(0.1)
    raise AssertionError(f"piece {name} never listed as ready")


async def test_new_tune_composes_then_shares_the_cache(local_client: Client, browser: httpx.AsyncClient) -> None:
    await sign_in(browser, f"brahms-{uuid.uuid4().hex[:6]}")
    assert (await browser.get("/api/me/tunes")).json() == []

    first = (await browser.post("/api/me/tunes/new")).json()
    assert first["status"] == "composing" and first["grade"] == 5
    # Asking again while it composes returns the same piece instead of starting another.
    assert (await browser.post("/api/me/tunes/new")).json()["name"] == first["name"]

    await local_client.get_workflow_handle(piece_workflow_id(first["name"])).signal("finish")
    ready = (await browser.get(f"/api/pieces/{first['name']}")).json()
    assert (ready["status"], ready["musicxml"], ready["title"]) == ("ready", MUSICXML, f"Piece {first['name']}")
    await wait_until_listed_ready(local_client, first["name"])

    # Another user at the same grade is given the cached piece; nothing new is composed.
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as other:
        await sign_in(other, f"schumann-{uuid.uuid4().hex[:6]}")
        shared = (await other.post("/api/me/tunes/new")).json()
        assert (shared["name"], shared["status"], shared["musicxml"]) == (first["name"], "ready", MUSICXML)
        assert [t["name"] for t in (await other.get("/api/me/tunes")).json()] == [first["name"]]

    # The first user has seen it, so they get a new piece.
    second = (await browser.post("/api/me/tunes/new")).json()
    assert second["name"] != first["name"] and second["status"] == "composing"
    assert [t["name"] for t in (await browser.get("/api/me/tunes")).json()] == [second["name"], first["name"]]


async def test_unknown_or_invalid_piece(browser: httpx.AsyncClient) -> None:
    assert (await browser.get("/api/pieces/abc")).status_code == 401
    await sign_in(browser, f"liszt-{uuid.uuid4().hex[:6]}")
    assert (await browser.get("/api/pieces/zz9")).status_code == 404
    assert (await browser.get("/api/pieces/NOT-A-NAME")).status_code == 422
    # Still signed in: a missing piece must not end the session.
    assert (await browser.get("/api/me")).status_code == 200
