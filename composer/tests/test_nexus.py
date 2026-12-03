"""The composer's Nexus service, called from a workflow through a real Nexus endpoint.

Runs on a local Temporal dev server (the time-skipping test server has no Nexus or workflow
listing), with the scripted model from test_workflow standing in for the AI.
"""

import asyncio
import uuid
from collections.abc import AsyncIterator

import pytest
import temporalio.api.nexus.v1
import temporalio.api.operatorservice.v1
from pydantic_ai.durable_exec.temporal import PydanticAIPlugin
from temporalio.client import Client
from temporalio.testing import WorkflowEnvironment
from temporalio.worker import Worker

import test_workflow
from composer.temporal import create_worker
from nexus_caller import NexusCallerWorkflow
from test_workflow import ScriptedPieceWorkflow, matching_score


async def create_endpoint(client: Client, name: str, task_queue: str) -> None:
    await client.operator_service.create_nexus_endpoint(
        temporalio.api.operatorservice.v1.CreateNexusEndpointRequest(
            spec=temporalio.api.nexus.v1.EndpointSpec(
                name=name,
                target=temporalio.api.nexus.v1.EndpointTarget(
                    worker=temporalio.api.nexus.v1.EndpointTarget.Worker(
                        namespace=client.namespace, task_queue=task_queue
                    )
                ),
            )
        )
    )


@pytest.fixture
async def client() -> AsyncIterator[Client]:
    # The grade search attribute that scripts/setup-temporal.sh adds to the composer's namespace.
    async with await WorkflowEnvironment.start_local(
        plugins=[PydanticAIPlugin()], dev_server_extra_args=["--search-attribute", "grade=Int"]
    ) as env:
        yield env.client


async def test_start_get_find_and_keep_through_nexus(client: Client, monkeypatch: pytest.MonkeyPatch):
    composer_queue = f"composer-{uuid.uuid4()}"
    caller_queue = f"caller-{uuid.uuid4()}"
    endpoint = f"composer-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("COMPOSER_TASK_QUEUE", composer_queue)
    test_workflow.calls.clear()
    # A new title only if Nexus passed on the first piece's as one to avoid.
    monkeypatch.setattr(
        test_workflow,
        "script",
        lambda brief, call: matching_score(brief, title="Evening Song" if "- Morning Walk" in brief else "Morning Walk"),
    )
    await create_endpoint(client, endpoint, composer_queue)

    async with (
        create_worker(client, composer_queue, ScriptedPieceWorkflow),
        Worker(client, task_queue=caller_queue, workflows=[NexusCallerWorkflow]),
    ):
        # find_piece lists workflows, which are indexed a moment after they change.
        report = None
        for _ in range(3):
            report = await client.execute_workflow(
                NexusCallerWorkflow.run, endpoint, id=f"caller-{uuid.uuid4()}", task_queue=caller_queue
            )
            if report.found_when_not_excluded is not None:
                break
            await asyncio.sleep(1)

        # A second piece: start_piece passes the first one's title on, to be avoided.
        second = await client.execute_workflow(
            NexusCallerWorkflow.run, endpoint, id=f"caller-{uuid.uuid4()}", task_queue=caller_queue
        )
    assert second.ready_title == "Evening Song"

    assert report is not None
    assert report.started_status == "composing"
    assert report.ready_title == "Morning Walk"
    assert report.musicxml_length > 0
    assert not report.status_only_has_musicxml
    assert report.found_when_not_excluded == report.name
    assert report.found_when_excluded is None
    assert report.expired_lookup_is_none
    # keep_piece moved the piece's expiry to 30 days from then; a missing piece isn't kept.
    assert report.kept and report.expires_after_keep.startswith("30 days")
    assert not report.expired_kept
