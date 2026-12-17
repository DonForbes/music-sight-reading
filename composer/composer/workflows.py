"""PieceWorkflow: composes one sight-reading piece and keeps it available for a number of days."""

import asyncio
from datetime import timedelta
from typing import ClassVar

from temporalio import workflow
from temporalio.exceptions import ApplicationError

with workflow.unsafe.imports_passed_through():
    from pydantic_ai import Agent
    from pydantic_ai.durable_exec.temporal import PydanticAIWorkflow
    from pydantic_ai.exceptions import UnexpectedModelBehavior

    from .agent import composer_agent, grade_brief
    from .grades import GRADE_TABLE_PATCH, keys_for, time_signatures_for
    from .themes import THEMES
    from .models import ComposedPiece, ComposeRequest, PieceRequest, PieceResult, PieceStatus
    from .musicxml import validate_musicxml

# Fresh agent runs when the model can't produce a valid score within one run's output retries.
MAX_COMPOSE_RUNS = 3


@workflow.defn
class PieceWorkflow(PydanticAIWorkflow):
    """Workflow ID piece-<name>. Query get_piece for the MusicXML; it completes keep_days after it
    started, or after the last keep signal (sent whenever a user opens the piece to play), or fails
    straight away if the piece can't be composed.

    The agent runs inside the workflow: Pydantic AI's TemporalDurability turns each model request
    into an activity, so a worker restart resumes the conversation instead of starting it again.
    """

    agent: ClassVar[Agent[ComposeRequest, str]] = composer_agent
    __pydantic_ai_agents__ = [composer_agent]

    @workflow.init
    def __init__(self, request: PieceRequest) -> None:
        self._request = request
        self._created_at = workflow.now()
        self._expires_at = self._created_at + timedelta(days=request.keep_days)
        self._piece: ComposedPiece | None = None
        self._error: str | None = None

    @workflow.run
    async def run(self, request: PieceRequest) -> None:
        # Pieces are listed by their grade search attribute (set when the piece is started); the memo
        # adds what a listing shows without querying each one: creation time and status.
        workflow.upsert_memo(
            {"grade": request.grade, "created_at": self._created_at.isoformat(), "status": PieceStatus.COMPOSING.value}
        )
        # Pieces started before the current grade tables replay with the ones they were composed under:
        # otherwise their scores could fail validation on replay and the agent would ask for another.
        legacy = not workflow.patched(GRADE_TABLE_PATCH)
        rng = workflow.random()
        key = rng.choice(keys_for(request.grade, legacy))
        compose = ComposeRequest(
            grade=request.grade,
            name=request.name,
            key_name=key.name,
            key_fifths=key.fifths,
            key_mode=key.mode,
            time_signature=rng.choice(time_signatures_for(request.grade, legacy)),
            legacy_grade_table=legacy,
            theme=rng.choice(THEMES),
            avoid_titles=request.avoid_titles,
        )
        try:
            self._piece = await self._compose(compose)
            workflow.upsert_memo({"status": PieceStatus.READY.value, "title": self._piece.info.title})
        except Exception as err:
            # The workflow fails; get_piece still answers on the closed workflow, with the reason.
            self._error = f"{type(err).__name__}: {err.cause if getattr(err, 'cause', None) else err}"
            raise
        # Each keep signal moves the expiry on: wait again until no signal has moved it.
        while (remaining := self._expires_at - workflow.now()) > timedelta(0):
            expires_at = self._expires_at
            try:
                await workflow.wait_condition(lambda: self._expires_at != expires_at, timeout=remaining)
            except asyncio.TimeoutError:
                pass

    @workflow.signal
    def keep(self, keep_days: int) -> None:
        """Keeps the piece for keep_days from now, never for less than it already had. Sent through
        the keep_piece Nexus operation each time a user opens the piece to play it."""
        self._expires_at = max(self._expires_at, workflow.now() + timedelta(days=keep_days))

    async def _compose(self, request: ComposeRequest) -> ComposedPiece:
        for run in range(1, MAX_COMPOSE_RUNS + 1):
            try:
                result = await self.agent.run(grade_brief(request), deps=request)
            except UnexpectedModelBehavior as err:
                workflow.logger.warning("Run %d for piece %s gave no valid score: %s", run, request.name, err)
                continue
            # The output validator has already checked the score; this reads its details back out.
            return ComposedPiece(
                info=validate_musicxml(result.output, request.grade, request.legacy_grade_table),
                musicxml=result.output,
                model=result.response.model_name or "unknown",
            )
        raise ApplicationError(
            f"The model gave no valid score in {MAX_COMPOSE_RUNS} runs", type="NoValidScore", non_retryable=True
        )

    @workflow.query
    def get_piece(self) -> PieceResult:
        piece = self._piece
        status = PieceStatus.READY if piece else PieceStatus.FAILED if self._error else PieceStatus.COMPOSING
        return PieceResult(
            name=self._request.name,
            grade=self._request.grade,
            created_at=self._created_at,
            expires_at=self._expires_at,
            status=status,
            info=piece.info if piece else None,
            musicxml=piece.musicxml if piece else None,
            model=piece.model if piece else None,
            error=self._error,
        )
