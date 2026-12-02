"""Sight-reading pieces through the REST API: UserWorkflow calls the composer through Nexus.

Runs on a local Temporal dev server (the time-skipping test server has no Nexus), with
fake_composer.FakeComposer serving the composer's Nexus operations behind a real endpoint.
"""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
import pytest
import temporalio.api.nexus.v1
import temporalio.api.operatorservice.v1
from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

from fake_composer import MUSICXML, FakeComposer
from sight_reading import api as api_module
from sight_reading.api import app
from sight_reading.ratelimit import RateLimiter
from sight_reading.temporal import TASK_QUEUE, create_worker, workflow_id_for
from sight_reading.workflows import UserWorkflow


@dataclass
class Stack:
    client: Client
    composer: FakeComposer


async def create_endpoint(client: Client, name: str, task_queue: str) -> None:
    await client.operator_service.create_nexus_endpoint(
        temporalio.api.operatorservice.v1.CreateNexusEndpointRequest(
            spec=temporalio.api.nexus.v1.EndpointSpec(
                name=name,
                target=temporalio.api.nexus.v1.EndpointTarget(
                    worker=temporalio.api.nexus.v1.EndpointTarget.Worker(namespace=client.namespace, task_queue=task_queue)
                ),
            )
        )
    )


@pytest.fixture
async def stack(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Stack]:
    endpoint = f"composer-{uuid.uuid4().hex[:8]}"
    composer_queue = f"composer-{uuid.uuid4()}"
    monkeypatch.setattr(api_module, "COMPOSER_NEXUS_ENDPOINT", endpoint)
    composer = FakeComposer()
    async with await WorkflowEnvironment.start_local(data_converter=pydantic_data_converter) as env:
        await create_endpoint(env.client, endpoint, composer_queue)
        async with (
            create_worker(env.client),
            Worker(env.client, task_queue=composer_queue, nexus_service_handlers=[composer]),
        ):
            app.state.client = env.client
            app.state.login_limiter = RateLimiter(attempts=0, window_seconds=60)
            yield Stack(env.client, composer)


def browser() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def sign_in(client: httpx.AsyncClient, user: str) -> None:
    response = await client.post("/api/auth/password", json={"userName": user, "password": "secret"})
    assert response.status_code == 200


async def open_tune(client: httpx.AsyncClient, piece: dict) -> dict:
    response = await client.post("/api/me/tunes/open", json={"name": piece["name"], "runId": piece["runId"]})
    assert response.status_code == 200, response.text
    return response.json()


async def test_new_tune_composes_then_shares_the_cache(stack: Stack) -> None:
    async with browser() as first, browser() as second:
        await sign_in(first, "brahms")
        assert (await first.get("/api/me/tunes")).json() == []

        new = (await first.post("/api/me/tunes/new")).json()
        assert (new["status"], new["grade"], new["musicxml"]) == ("composing", 5, None)
        # Asking again while it composes returns the same piece instead of starting another.
        assert (await first.post("/api/me/tunes/new")).json()["name"] == new["name"]
        assert (await open_tune(first, new))["status"] == "composing"
        assert stack.composer.started == 1

        stack.composer.finish(new["name"])
        ready = await open_tune(first, new)
        assert (ready["status"], ready["title"], ready["timeSignature"], ready["musicxml"]) == (
            "ready", f"Piece {new['name']}", "3/4", MUSICXML,
        )

        # The user's workflow keeps the index entry, not the score.
        [tune] = (await first.get("/api/me/tunes")).json()
        assert (tune["name"], tune["runId"], tune["status"], tune["title"], tune["bars"]) == (
            new["name"], new["runId"], "ready", f"Piece {new['name']}", 8,
        )
        handle = stack.client.get_workflow_handle_for(UserWorkflow.run, workflow_id_for("brahms"))
        assert all("score-partwise" not in t.model_dump_json() for t in await handle.query(UserWorkflow.get_tunes))

        # Another user at the same grade is given the cached piece; nothing new is composed.
        await sign_in(second, "schumann")
        shared = (await second.post("/api/me/tunes/new")).json()
        assert (shared["name"], shared["runId"], shared["musicxml"]) == (new["name"], new["runId"], MUSICXML)
        assert stack.composer.started == 1

        # The first user has seen it, so they get a new piece.
        again = (await first.post("/api/me/tunes/new")).json()
        assert again["name"] != new["name"] and again["status"] == "composing"
        assert [t["name"] for t in (await first.get("/api/me/tunes")).json()] == [again["name"], new["name"]]


async def test_expired_piece(stack: Stack) -> None:
    async with browser() as user:
        await sign_in(user, "liszt")
        piece = (await user.post("/api/me/tunes/new")).json()
        stack.composer.finish(piece["name"])
        stack.composer.expire(piece["name"])

        expired = await open_tune(user, piece)
        assert expired["status"] == "expired" and expired["musicxml"] is None
        assert (await user.get("/api/me/tunes")).json()[0]["status"] == "expired"
        # An expired latest piece doesn't block a new one.
        assert (await user.post("/api/me/tunes/new")).json()["name"] != piece["name"]

        # A piece the user was never given is refused, without ending their session.
        response = await user.post("/api/me/tunes/open", json={"name": "zzz", "runId": "nope"})
        assert response.status_code == 409
        assert (await user.get("/api/me")).status_code == 200


async def test_open_needs_a_valid_name(stack: Stack) -> None:
    async with browser() as user:
        assert (await user.post("/api/me/tunes/new")).status_code == 401
        await sign_in(user, "chopin")
        bad = await user.post("/api/me/tunes/open", json={"name": "NOT-A-NAME", "runId": "x"})
        assert bad.status_code == 422
