"""Types that cross the Temporal boundary: workflow input, activity input/output and the query result."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

# Lower-case letters and digits, so names are easy to read out and type.
PIECE_NAME_PATTERN = r"^[a-z0-9]{3}$"
PieceName = Annotated[str, Field(pattern=PIECE_NAME_PATTERN)]
Grade = Annotated[int, Field(ge=1, le=8)]

WORKFLOW_ID_PREFIX = "piece-"


def workflow_id_for(name: str) -> str:
    return WORKFLOW_ID_PREFIX + name


class PieceRequest(BaseModel):
    """Input to PieceWorkflow."""

    grade: Grade
    name: PieceName
    # How long the workflow keeps the piece available to queries before it completes.
    keep_days: int = Field(default=7, ge=1)


class ComposeRequest(BaseModel):
    """Input to the compose_piece activity. The workflow picks the key and time signature, so pieces
    vary rather than all landing in the model's favourite C major 4/4."""

    grade: Grade
    name: PieceName
    key_name: str
    key_fifths: int
    key_mode: str
    time_signature: str


class PieceInfo(BaseModel):
    """What the validator read back out of a MusicXML score."""

    title: str
    key_fifths: int
    key_mode: str | None
    time_signature: str
    bars: int


class ComposedPiece(BaseModel):
    """Output of the compose_piece activity."""

    info: PieceInfo
    musicxml: str
    model: str


class PieceStatus(StrEnum):
    COMPOSING = "composing"
    READY = "ready"
    FAILED = "failed"


class PieceResult(BaseModel):
    """Returned by the get_piece query. musicxml is set once status is READY."""

    name: str
    grade: int
    created_at: datetime
    expires_at: datetime
    status: PieceStatus
    info: PieceInfo | None = None
    musicxml: str | None = None
    model: str | None = None
    error: str | None = None
