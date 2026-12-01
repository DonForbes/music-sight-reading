"""Sight-reading pieces written by the composer worker (composer/), and the shared cache of them.

Each piece is a PieceWorkflow on the composer's task queue, with the ID piece-<name>. The backend
never imports the composer's code: it starts the workflow by type name and reads it through its
get_piece query and its memo, using the composer's wire format (plain snake_case JSON) below.
"""

import logging
import os
import random
from datetime import datetime

from pydantic import BaseModel, Field
from temporalio.client import Client
from temporalio.service import RPCError, RPCStatusCode

from .models import PieceView, Tune

log = logging.getLogger(__name__)

PIECE_WORKFLOW_TYPE = "PieceWorkflow"
PIECE_ID_PREFIX = "piece-"
PIECE_NAME_PATTERN = r"^[a-z0-9]{3}$"
PIECE_NAME_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
COMPOSER_TASK_QUEUE = os.environ.get("COMPOSER_TASK_QUEUE", "").strip() or "music-composer"
# How long a piece the backend asks for stays in the shared cache.
PIECE_KEEP_DAYS = 7
# Upper bound on the running pieces scanned when looking for one the user hasn't seen.
MAX_PIECES_SCANNED = 500


def piece_workflow_id(name: str) -> str:
    return PIECE_ID_PREFIX + name


# ----- the composer's wire format (mirrors composer/composer/models.py) -----


class PieceRequest(BaseModel):
    grade: int = Field(ge=1, le=8)
    name: str = Field(pattern=PIECE_NAME_PATTERN)
    keep_days: int = Field(default=PIECE_KEEP_DAYS, ge=1)


class PieceInfo(BaseModel):
    title: str
    key_fifths: int
    key_mode: str | None
    time_signature: str
    bars: int


class PieceResult(BaseModel):
    name: str
    grade: int
    created_at: datetime
    expires_at: datetime
    status: str  # composing, ready or failed
    info: PieceInfo | None = None
    musicxml: str | None = None
    model: str | None = None
    error: str | None = None


# ----- reading pieces -----


class PieceGone(Exception):
    """The piece's workflow no longer exists: it expired and Temporal has deleted its history."""


async def get_piece(client: Client, name: str, run_id: str | None = None) -> PieceResult:
    """The piece called name: a particular run of it, or the latest when run_id is None."""
    handle = client.get_workflow_handle(piece_workflow_id(name), run_id=run_id)
    try:
        return await handle.query("get_piece", result_type=PieceResult)
    except RPCError as err:
        if err.status == RPCStatusCode.NOT_FOUND:
            raise PieceGone(name) from err
        raise


def piece_view(piece: PieceResult) -> PieceView:
    info = piece.info
    return PieceView(
        name=piece.name,
        grade=piece.grade,
        status=piece.status,
        created_at=piece.created_at,
        expires_at=piece.expires_at,
        title=info.title if info else None,
        time_signature=info.time_signature if info else None,
        bars=info.bars if info else None,
        musicxml=piece.musicxml,
        error=piece.error,
    )


async def find_unseen_piece(client: Client, grade: int, seen: list[Tune]) -> Tune | None:
    """A ready piece at this grade that the user hasn't been shown, from the running pieces.

    PieceWorkflow keeps its grade, creation time and status in its memo, so one listing is enough.
    Seen pieces are matched on name and run ID, because a name is reused once its piece expires.
    """
    seen_keys = {(tune.name, tune.run_id) for tune in seen}
    candidates: list[Tune] = []
    query = f"WorkflowType = '{PIECE_WORKFLOW_TYPE}' AND ExecutionStatus = 'Running'"
    async for execution in client.list_workflows(query, limit=MAX_PIECES_SCANNED):
        memo = await execution.memo()
        if memo.get("status") != "ready" or memo.get("grade") != grade:
            continue
        name = execution.id.removeprefix(PIECE_ID_PREFIX)
        if (name, execution.run_id) not in seen_keys:
            created_at = datetime.fromisoformat(memo["created_at"])
            candidates.append(
                Tune(name=name, run_id=execution.run_id, grade=grade, created_at=created_at, title=memo.get("title"))
            )
    return random.choice(candidates) if candidates else None
