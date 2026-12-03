"""The composer's side of its Nexus service (nexus_service.py): runs on the composer worker.

Every operation is synchronous: each returns within a moment. start_piece starts a
PieceWorkflow on its own rather than as a workflow-run operation, so the piece lives its full
keep_days whatever happens to the caller, and later callers share it as part of the cache.
"""

import random

import nexusrpc
from nexusrpc.handler import StartOperationContext, service_handler, sync_operation
from temporalio import nexus
from temporalio.exceptions import WorkflowAlreadyStartedError
from temporalio.service import RPCError, RPCStatusCode

from . import config
from .catalogue import recent_titles
from .models import (
    PIECE_NAME_ALPHABET,
    FindPieceInput,
    FindPieceResult,
    GetPieceInput,
    GetPieceResult,
    KeepPieceInput,
    KeepPieceResult,
    PieceRef,
    PieceRequest,
    GRADE,
    PieceStatus,
    StartPieceInput,
    WORKFLOW_ID_PREFIX,
    search_attributes_for,
    workflow_id_for,
)
from .nexus_service import ComposerService
from .workflows import PieceWorkflow

# Upper bound on the running pieces scanned by find_piece.
MAX_PIECES_SCANNED = 500
# Names tried by start_piece before giving up, when the ones drawn are taken.
NAME_ATTEMPTS = 20


@service_handler(service=ComposerService)
class ComposerServiceHandler:
    @sync_operation
    async def find_piece(self, _ctx: StartOperationContext, input: FindPieceInput) -> FindPieceResult:
        """Lists the running pieces of the grade asked for, by their grade search attribute; each
        keeps its creation time and status (which changes once it is composed) in its memo."""
        excluded = {(key.name, key.run_id) for key in input.exclude}
        query = (
            f"WorkflowType = '{PieceWorkflow.__name__}' AND ExecutionStatus = 'Running'"
            f" AND {GRADE.name} = {int(input.grade)}"
        )
        candidates: list[PieceRef] = []
        async for execution in nexus.client().list_workflows(query, limit=MAX_PIECES_SCANNED):
            memo = await execution.memo()
            if memo.get("status") != PieceStatus.READY:
                continue
            name = execution.id.removeprefix(WORKFLOW_ID_PREFIX)
            if (name, execution.run_id) in excluded:
                continue
            candidates.append(
                PieceRef(
                    name=name,
                    run_id=execution.run_id,
                    grade=input.grade,
                    created_at=memo["created_at"],
                    status=PieceStatus.READY,
                    title=memo.get("title"),
                )
            )
        return FindPieceResult(piece=random.choice(candidates) if candidates else None)

    @sync_operation
    async def start_piece(self, ctx: StartOperationContext, input: StartPieceInput) -> PieceRef:
        """Starts a PieceWorkflow under a free three-character name.

        Nexus may deliver the same request more than once, so the names tried come from the
        request ID and each piece records the request that started it: a repeat finds the piece
        it started the first time instead of starting another.
        """
        client = nexus.client()
        # Recent titles, so the new piece gets a title of its own.
        avoid_titles = await recent_titles(client)
        names = random.Random(ctx.request_id)
        for _ in range(NAME_ATTEMPTS):
            name = "".join(names.choice(PIECE_NAME_ALPHABET) for _ in range(3))
            try:
                handle = await client.start_workflow(
                    PieceWorkflow.run,
                    PieceRequest(grade=input.grade, name=name, keep_days=input.keep_days, avoid_titles=avoid_titles),
                    id=workflow_id_for(name),
                    task_queue=config.task_queue(),
                    memo={"request_id": ctx.request_id},
                    search_attributes=search_attributes_for(input.grade),
                )
                run_id = handle.first_execution_run_id
            except WorkflowAlreadyStartedError:
                existing = await client.get_workflow_handle(workflow_id_for(name)).describe()
                if (await existing.memo()).get("request_id") != ctx.request_id:
                    continue  # Someone else's piece: try the next name.
                run_id = existing.run_id
            assert run_id is not None
            piece = (await self._query(name, run_id)).piece
            assert piece is not None
            return PieceRef(
                name=name, run_id=run_id, grade=input.grade, created_at=piece.created_at, status=piece.status
            )
        raise nexusrpc.HandlerError("No free name for a new piece; try again", type=nexusrpc.HandlerErrorType.UNAVAILABLE)

    @sync_operation
    async def get_piece(self, _ctx: StartOperationContext, input: GetPieceInput) -> GetPieceResult:
        result = await self._query(input.name, input.run_id)
        if result.piece is not None and not input.include_musicxml:
            result.piece.musicxml = None
        return result

    @sync_operation
    async def keep_piece(self, _ctx: StartOperationContext, input: KeepPieceInput) -> KeepPieceResult:
        handle = nexus.client().get_workflow_handle_for(PieceWorkflow.run, workflow_id_for(input.name), run_id=input.run_id)
        try:
            await handle.signal(PieceWorkflow.keep, input.keep_days)
        except RPCError as err:
            # The run has completed or failed, or Temporal has removed it.
            if err.status == RPCStatusCode.NOT_FOUND:
                return KeepPieceResult(kept=False)
            raise
        return KeepPieceResult(kept=True)

    async def _query(self, name: str, run_id: str) -> GetPieceResult:
        handle = nexus.client().get_workflow_handle_for(PieceWorkflow.run, workflow_id_for(name), run_id=run_id)
        try:
            return GetPieceResult(piece=await handle.query(PieceWorkflow.get_piece))
        except RPCError as err:
            if err.status == RPCStatusCode.NOT_FOUND:
                return GetPieceResult(piece=None)
            raise
