"""The composer's Nexus service, as the backend calls it.

The composer (composer/, its own namespace music-composer) writes sight-reading pieces. The backend
never connects to that namespace: it calls these operations through the Nexus endpoint named by
COMPOSER_NEXUS_ENDPOINT, from UserWorkflow (to pick a piece) and from the API as standalone
operations (to fetch and keep one). This is the backend's copy of the contract in
composer/composer/nexus_service.py and composer/composer/models.py; the service name, operation
names and field names (plain snake_case JSON) must stay the same in both. The full API, with what
each operation does, is the endpoint's description: composer/nexus-endpoint.md.
"""

import os
from datetime import datetime

import nexusrpc
from pydantic import BaseModel, Field

# The Nexus endpoint that routes to the composer's task queue in its namespace.
COMPOSER_NEXUS_ENDPOINT = os.environ.get("COMPOSER_NEXUS_ENDPOINT", "").strip() or "music-composer"
# How long a piece the backend asks for stays in the shared cache, from when it is started and again
# from each time a user opens it to play (keep_piece). The UI lists the pieces shown this recently.
PIECE_KEEP_DAYS = 7
PIECE_NAME_PATTERN = r"^[a-z0-9]{3}$"


class PieceKey(BaseModel):
    """Identifies one piece exactly: names are reused once a piece expires, run IDs never are."""

    name: str
    run_id: str


class PieceRef(PieceKey):
    grade: int
    created_at: datetime
    status: str  # composing, ready or failed
    title: str | None = None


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


class FindPieceInput(BaseModel):
    grade: int = Field(ge=1, le=8)
    exclude: list[PieceKey] = []


class FindPieceResult(BaseModel):
    piece: PieceRef | None = None


class StartPieceInput(BaseModel):
    grade: int = Field(ge=1, le=8)
    keep_days: int = Field(default=PIECE_KEEP_DAYS, ge=1)


class GetPieceInput(PieceKey):
    include_musicxml: bool = True


class GetPieceResult(BaseModel):
    # None once the piece has expired.
    piece: PieceResult | None = None


class KeepPieceInput(PieceKey):
    keep_days: int = Field(default=PIECE_KEEP_DAYS, ge=1)


class KeepPieceResult(BaseModel):
    # False once the piece has expired.
    kept: bool


@nexusrpc.service(name="ComposerService")
class ComposerService:
    find_piece: nexusrpc.Operation[FindPieceInput, FindPieceResult]
    start_piece: nexusrpc.Operation[StartPieceInput, PieceRef]
    get_piece: nexusrpc.Operation[GetPieceInput, GetPieceResult]
    keep_piece: nexusrpc.Operation[KeepPieceInput, KeepPieceResult]
