"""PieceWorkflow end to end: the real agent, made durable, against a scripted model."""

import re
import uuid
from collections.abc import AsyncIterator, Callable
from datetime import timedelta

import pytest
from pydantic_ai.durable_exec.temporal import PydanticAIPlugin
from pydantic_ai.exceptions import ModelAuthenticationError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel
from temporalio import workflow
from temporalio.client import Client, WorkflowExecutionStatus, WorkflowFailureError
from temporalio.testing import WorkflowEnvironment

from composer.agent import OUTPUT_RETRIES, build_agent
from composer.models import PieceRequest, PieceStatus, workflow_id_for
from composer.themes import THEMES
from composer.temporal import create_worker
from composer.workflows import MAX_COMPOSE_RUNS, PieceWorkflow
from scores import simple_score

TASK_QUEUE = f"test-{uuid.uuid4()}"

# What the scripted model replies to each request; set by each test. It runs in the model activity.
Script = Callable[[str, int], str]
script: Script = lambda brief, call: ""
calls: list[list[ModelMessage]] = []
# The running test environment, for tests that move its clock on.
env: WorkflowEnvironment

_BRIEF = re.compile(r"in \S+ \((major|minor), ([+-]\d+) fifths\) in (\d+)/4 time")


def matching_score(brief: str, **overrides) -> str:
    """A valid grade 1 score in the key and time signature the workflow asked for."""
    mode, fifths, beats = _BRIEF.search(brief).groups()  # type: ignore[union-attr]
    return simple_score(**({"fifths": int(fifths), "mode": mode, "beats": int(beats)} | overrides))


async def scripted(messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
    calls.append(messages)
    brief = str(messages[0].parts[-1].content)  # type: ignore[union-attr]
    yield script(brief, len(calls))


scripted_agent = build_agent(FunctionModel(stream_function=scripted, model_name="scripted"))


@workflow.defn(name="PieceWorkflow")
class ScriptedPieceWorkflow(PieceWorkflow):
    """The production workflow with the agent's model swapped for the scripted one."""

    agent = scripted_agent
    __pydantic_ai_agents__ = [scripted_agent]

    # Temporal needs the run method declared on the class it registers.
    @workflow.run
    async def run(self, request: PieceRequest) -> None:
        await super().run(request)


@pytest.fixture
async def client() -> AsyncIterator[Client]:
    global script, env
    calls.clear()
    async with await WorkflowEnvironment.start_time_skipping(plugins=[PydanticAIPlugin()]) as env:
        async with create_worker(env.client, TASK_QUEUE, ScriptedPieceWorkflow):
            yield env.client
    script = lambda brief, call: ""


async def start(client: Client, name: str, grade: int = 1, keep_days: int = 7):
    return await client.start_workflow(
        PieceWorkflow.run,
        PieceRequest(grade=grade, name=name, keep_days=keep_days),
        id=workflow_id_for(name),
        task_queue=TASK_QUEUE,
    )


async def test_composes_then_keeps_the_piece_for_keep_days(client: Client):
    global script
    script = lambda brief, call: matching_score(brief)
    handle = await start(client, "x7q")

    async def status() -> PieceStatus:
        return (await handle.query(PieceWorkflow.get_piece)).status

    while await status() == PieceStatus.COMPOSING:
        pass
    piece = await handle.query(PieceWorkflow.get_piece)
    assert piece.status == PieceStatus.READY
    assert (piece.name, piece.grade, piece.model) == ("x7q", 1, "scripted")
    assert piece.info and piece.info.title == "Morning Walk" and piece.info.bars == 4
    assert piece.musicxml and piece.musicxml.startswith("<?xml")
    assert piece.expires_at - piece.created_at == timedelta(days=7)
    memo = await (await handle.describe()).memo()
    assert memo == {"grade": 1, "created_at": piece.created_at.isoformat(), "status": "ready", "title": "Morning Walk"}

    # Time skips while the test waits on the result: the workflow sleeps out its seven days.
    await handle.result()
    assert (await handle.describe()).status == WorkflowExecutionStatus.COMPLETED
    assert (await handle.query(PieceWorkflow.get_piece)).status == PieceStatus.READY


async def test_keep_signal_extends_the_piece_from_now(client: Client):
    global script
    script = lambda brief, call: matching_score(brief)
    handle = await start(client, "kep", keep_days=2)
    while (await handle.query(PieceWorkflow.get_piece)).status == PieceStatus.COMPOSING:
        pass
    created = await handle.query(PieceWorkflow.get_piece)

    # A day on, a user opens it: it is kept for two days from then.
    await skip(client, timedelta(days=1))
    await handle.signal(PieceWorkflow.keep, 2)
    kept = await handle.query(PieceWorkflow.get_piece)
    assert kept.expires_at - created.created_at >= timedelta(days=3)
    # A shorter keep never brings the expiry forward.
    await handle.signal(PieceWorkflow.keep, 1)
    assert (await handle.query(PieceWorkflow.get_piece)).expires_at == kept.expires_at

    # It outlives its original two days, then expires at the new time.
    await skip(client, timedelta(days=1, hours=12))
    assert (await handle.describe()).status == WorkflowExecutionStatus.RUNNING
    await handle.result()
    assert (await handle.describe()).status == WorkflowExecutionStatus.COMPLETED


async def skip(_client: Client, duration: timedelta) -> None:
    """Moves the time-skipping server's clock on (it only skips by itself while awaiting a result)."""
    await env.sleep(duration)


async def test_picks_a_theme_and_passes_on_the_titles_to_avoid(client: Client):
    global script
    script = lambda brief, call: matching_score(brief)
    handle = await client.start_workflow(
        PieceWorkflow.run,
        PieceRequest(grade=1, name="thm", keep_days=1, avoid_titles=["Lantern Waltz"]),
        id=workflow_id_for("thm"),
        task_queue=TASK_QUEUE,
    )
    await handle.result()

    brief = str(calls[0][0].parts[-1].content)  # type: ignore[union-attr]
    assert any(f"Theme: {theme}." in brief for theme in THEMES)
    assert "- Lantern Waltz" in brief


async def test_invalid_score_goes_back_to_the_model(client: Client):
    global script
    script = lambda brief, call: matching_score(brief, bars=6) if call == 1 else matching_score(brief)
    handle = await start(client, "r2d", keep_days=1)
    await handle.result()

    assert len(calls) == 2
    retry = "\n".join(str(getattr(part, "content", "")) for part in calls[1][-1].parts)
    assert "Grade 1 needs 4 bars; the score has 6" in retry
    assert (await handle.query(PieceWorkflow.get_piece)).info.bars == 4  # type: ignore[union-attr]


async def test_fails_after_repeated_invalid_scores(client: Client):
    global script
    script = lambda brief, call: "not music"
    handle = await start(client, "bad")

    with pytest.raises(WorkflowFailureError):
        await handle.result()
    assert len(calls) == MAX_COMPOSE_RUNS * (OUTPUT_RETRIES + 1)
    piece = await handle.query(PieceWorkflow.get_piece)
    assert piece.status == PieceStatus.FAILED
    assert "no valid score" in (piece.error or "")


async def test_rejected_api_key_fails_without_retrying(client: Client):
    global script

    def reject(brief: str, call: int) -> str:
        # What the Anthropic and OpenAI models raise for an HTTP 401 or 403.
        raise ModelAuthenticationError(model_name="scripted", message="invalid x-api-key")

    script = reject
    handle = await start(client, "key")

    with pytest.raises(WorkflowFailureError):
        await handle.result()
    assert len(calls) == 1
    assert (await handle.query(PieceWorkflow.get_piece)).status == PieceStatus.FAILED


def test_request_validation():
    with pytest.raises(ValueError):
        PieceRequest(grade=9, name="abc")
    with pytest.raises(ValueError):
        PieceRequest(grade=1, name="ABCD")
    assert PieceRequest(grade=1, name="a1b").keep_days == 7
