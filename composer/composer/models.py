"""Types that cross the Temporal boundary: workflow input, activity input/output and the query result."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field
from temporalio.common import SearchAttributeKey, SearchAttributePair, TypedSearchAttributes

# Lower-case letters and digits, so names are easy to read out and type.
PIECE_NAME_PATTERN = r"^[a-z0-9]{3}$"
PIECE_NAME_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"
PieceName = Annotated[str, Field(pattern=PIECE_NAME_PATTERN)]
Grade = Annotated[int, Field(ge=1, le=8)]

WORKFLOW_ID_PREFIX = "piece-"


def workflow_id_for(name: str) -> str:
    return WORKFLOW_ID_PREFIX + name


# Every PieceWorkflow is started with its grade in this search attribute, so pieces of one grade
# can be listed directly. It must exist in the namespace first: scripts/setup-temporal.sh adds it.
GRADE = SearchAttributeKey.for_int("grade")


def search_attributes_for(grade: int) -> TypedSearchAttributes:
    return TypedSearchAttributes([SearchAttributePair(GRADE, grade)])


class PieceRequest(BaseModel):
    """Input to PieceWorkflow."""

    grade: Grade
    name: PieceName
    # How long the workflow keeps the piece available to queries before it completes.
    keep_days: int = Field(default=7, ge=1)
    # Titles of recent pieces, collected by whoever starts the piece (workflow code can't list
    # workflows): the composer is told not to reuse them.
    avoid_titles: list[str] = []


class ComposeRequest(BaseModel):
    """What the agent is asked to write. The workflow picks the key, time signature and theme, so
    pieces vary rather than all landing in the model's favourite C major 4/4 and favourite title."""

    grade: Grade
    name: PieceName
    key_name: str
    key_fifths: int
    key_mode: str
    time_signature: str
    # What the piece is about: its title and character come from it (see themes.py).
    theme: str = ""
    avoid_titles: list[str] = []
    # Whether the piece was started under the grade tables before GRADE_TABLE_PATCH (see grades.py);
    # its prompt and validation then use those tables.
    legacy_grade_table: bool = False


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


# ----- the Nexus service's operation types (see nexus_service.py) -----


class PieceKey(BaseModel):
    """Identifies one piece exactly: names are reused once a piece expires, run IDs never are."""

    name: str
    run_id: str


class PieceRef(PieceKey):
    """A piece's index entry: enough for a caller to list it and to fetch it again later."""

    grade: int
    created_at: datetime
    status: PieceStatus
    title: str | None = None


class FindPieceInput(BaseModel):
    grade: Grade
    # Pieces the caller has already seen.
    exclude: list[PieceKey] = []


class FindPieceResult(BaseModel):
    piece: PieceRef | None = None


class StartPieceInput(BaseModel):
    grade: Grade
    keep_days: int = Field(default=7, ge=1)


class GetPieceInput(PieceKey):
    # The MusicXML is tens of kilobytes; leave it out when only the status is wanted.
    include_musicxml: bool = True


class GetPieceResult(BaseModel):
    # None once the piece has expired and Temporal has removed its workflow.
    piece: PieceResult | None = None


class KeepPieceInput(PieceKey):
    # The piece is kept for this long from now (never for less than it already had).
    keep_days: int = Field(default=7, ge=1)


class KeepPieceResult(BaseModel):
    # False once the piece has expired: its workflow has completed (or failed) and can't be kept.
    kept: bool
