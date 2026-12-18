"""Sight-reading pieces through the REST API: UserWorkflow picks pieces through Nexus, and the API
fetches them with standalone Nexus operations.

Runs on a local Temporal dev server (the time-skipping test server has no Nexus), with
fake_composer.FakeComposer serving the composer's Nexus operations behind a real endpoint.
"""

import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta

import httpx
import pytest
import temporalio.api.nexus.v1
import temporalio.api.operatorservice.v1
from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Replayer, Worker

from fake_composer import MUSICXML, FakeComposer
from sight_reading import api as api_module
from sight_reading.api import app
from sight_reading.ratelimit import RateLimiter
from sight_reading.temporal import create_worker, workflow_id_for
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


async def history_events(stack: Stack, user: str) -> list:
    handle = stack.client.get_workflow_handle_for(UserWorkflow.run, workflow_id_for(user))
    return list((await handle.fetch_history()).events)


async def test_new_tune_composes_then_shares_the_cache(stack: Stack) -> None:
    async with browser() as first, browser() as second:
        await sign_in(first, "brahms")
        assert (await first.get("/api/me/tunes")).json() == []

        new = (await first.post("/api/me/tunes/new")).json()
        assert (new["status"], new["grade"], new["musicxml"]) == ("composing", 5, None)
        # Asking again while it composes returns the same piece instead of starting another.
        assert (await first.post("/api/me/tunes/new")).json()["name"] == new["name"]
        assert stack.composer.started == 1
        # Polling it while it composes doesn't touch the user's workflow history.
        before = len(await history_events(stack, "brahms"))
        assert (await open_tune(first, new))["status"] == "composing"
        assert (await open_tune(first, new))["status"] == "composing"
        assert len(await history_events(stack, "brahms")) == before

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
        # The score never passes through the user's workflow, so it isn't in its history either.
        assert not any(b"score-partwise" in event.SerializeToString() for event in await history_events(stack, "brahms"))

        # Another user at the same grade is given the cached piece; nothing new is composed.
        await sign_in(second, "schumann")
        shared = (await second.post("/api/me/tunes/new")).json()
        assert (shared["name"], shared["runId"], shared["musicxml"]) == (new["name"], new["runId"], MUSICXML)
        assert stack.composer.started == 1

        # The first user has seen it, so they get a new piece.
        again = (await first.post("/api/me/tunes/new")).json()
        assert again["name"] != new["name"] and again["status"] == "composing"
        assert [t["name"] for t in (await first.get("/api/me/tunes")).json()] == [again["name"], new["name"]]


async def test_playing_a_piece_keeps_it_and_moves_it_up(stack: Stack, monkeypatch: pytest.MonkeyPatch) -> None:
    async with browser() as user:
        await sign_in(user, "clara")
        first = (await user.post("/api/me/tunes/new")).json()
        # Still composing: not shown to play yet, so not kept.
        assert (await open_tune(user, first))["status"] == "composing"
        assert stack.composer.kept == []
        stack.composer.finish(first["name"])
        assert (await open_tune(user, first))["status"] == "ready"
        assert stack.composer.kept == [first["name"]]

        second = (await user.post("/api/me/tunes/new")).json()
        stack.composer.finish(second["name"])
        await open_tune(user, second)
        assert [t["name"] for t in (await user.get("/api/me/tunes")).json()] == [second["name"], first["name"]]

        # Playing the older piece again keeps it for another week and puts it back on top.
        again = await open_tune(user, first)
        assert stack.composer.kept == [first["name"], second["name"], first["name"]]
        [top, _] = (await user.get("/api/me/tunes")).json()
        assert top["name"] == first["name"] and top["expiresAt"] == again["expiresAt"]

        # Pieces not shown in the last week aren't listed, but are still never given again.
        monkeypatch.setattr(api_module, "RECENT_TUNES", timedelta(0))
        assert (await user.get("/api/me/tunes")).json() == []
        third = (await user.post("/api/me/tunes/new")).json()
        assert third["name"] not in (first["name"], second["name"]) and third["status"] == "composing"

    # The Nexus calls replay deterministically.
    handle = stack.client.get_workflow_handle_for(UserWorkflow.run, workflow_id_for("clara"))
    replayer = Replayer(workflows=[UserWorkflow], data_converter=pydantic_data_converter)
    await replayer.replay_workflow(await handle.fetch_history())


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


async def test_failed_piece_is_replaced(stack: Stack) -> None:
    async with browser() as user:
        await sign_in(user, "mahler")
        piece = (await user.post("/api/me/tunes/new")).json()
        stack.composer.fail(piece["name"])

        # Asking for a new piece checks on the one composing, sees it failed, and starts another.
        again = (await user.post("/api/me/tunes/new")).json()
        assert again["name"] != piece["name"] and again["status"] == "composing"
        assert stack.composer.started == 2
        tunes = (await user.get("/api/me/tunes")).json()
        assert [(t["name"], t["status"]) for t in tunes] == [(again["name"], "composing"), (piece["name"], "failed")]

        failed = await open_tune(user, piece)
        assert failed["status"] == "failed" and "NoValidScore" in failed["error"]


async def test_submitted_scores_show_in_history(stack: Stack) -> None:
    async with browser() as user:
        await sign_in(user, "grieg")
        assert (await user.get("/api/me")).json()["settings"]["scoringStrictness"] == "standard"
        piece = (await user.post("/api/me/tunes/new")).json()
        stack.composer.finish(piece["name"])
        await open_tune(user, piece)
        # Opening and playing a piece isn't practice for the streak until a score is submitted.
        assert (await user.get("/api/me/summary")).json()["currentStreak"] == 0

        body = {"name": piece["name"], "runId": piece["runId"], "score": 0.62, "noteAccuracy": 0.8,
                "timingAccuracy": 0.5, "strictness": "strict", "utcOffsetMinutes": 60}
        response = await user.post("/api/me/tunes/score", json=body)
        assert response.status_code == 200, response.text
        saved = response.json()
        assert (saved["title"], saved["grade"], saved["score"]) == (f"Piece {piece['name']}", 5, 0.62)

        [result] = (await user.get("/api/me/history")).json()["sightReading"]
        assert (result["name"], result["strictness"], result["timingAccuracy"]) == (piece["name"], "strict", 0.5)

        # The home screen's summary: sight reading's totals, and the submission starts the streak.
        summary = (await user.get("/api/me/summary")).json()
        assert summary["sightReading"] == {"submissions": 1, "averageScore": 0.62, "bestScore": 0.62}
        assert (summary["notes"]["tests"], summary["keys"]["tests"], summary["currentStreak"]) == (0, 0, 1)

        # Only the user's own pieces, and scores between 0 and 1.
        assert (await user.post("/api/me/tunes/score", json={**body, "name": "zzz"})).status_code == 409
        assert (await user.post("/api/me/tunes/score", json={**body, "score": 1.5})).status_code == 422


async def test_open_needs_a_valid_name(stack: Stack) -> None:
    async with browser() as user:
        assert (await user.post("/api/me/tunes/new")).status_code == 401
        await sign_in(user, "chopin")
        bad = await user.post("/api/me/tunes/open", json={"name": "NOT-A-NAME", "runId": "x"})
        assert bad.status_code == 422
