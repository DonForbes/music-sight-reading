"""The composer's Nexus service: how workflows in other namespaces find, start and read pieces.

Callers (the backend's UserWorkflow, in music-sight-reading) reach it through the Nexus endpoint
music-composer, which routes to this worker's task queue in the music-composer namespace. The full
API, as shown on the endpoint in the Temporal UI, is in composer/nexus-endpoint.md; keep the two in
step. The backend keeps its own copy of this contract in backend/sight_reading/composer_service.py;
the service name, operation names and field names must stay the same in all three.

Conventions:
- Every operation is synchronous: it answers in a moment and never waits for a piece to be composed.
- Inputs and outputs are JSON objects with snake_case fields; times are ISO 8601 in UTC.
- A piece is identified by its name and run ID together (PieceKey): names are three lower-case
  letters or digits and are reused once a piece expires, run IDs never are.
- Pieces live for keep_days (default 7) whatever happens to the caller, and keep_piece extends that
  each time a user opens one to play. Any caller may be given any ready piece: together they are a
  shared cache.
"""

import nexusrpc

from .models import (
    FindPieceInput,
    FindPieceResult,
    GetPieceInput,
    GetPieceResult,
    KeepPieceInput,
    KeepPieceResult,
    PieceRef,
    StartPieceInput,
)

SERVICE_NAME = "ComposerService"


@nexusrpc.service(name=SERVICE_NAME)
class ComposerService:
    find_piece: nexusrpc.Operation[FindPieceInput, FindPieceResult]
    """A ready piece at a grade that the caller hasn't seen, chosen at random from the cache.

    Input: the grade (1 to 8) and the pieces to leave out (usually every piece the user has been
    given). Output: a PieceRef, or no piece when there is none. Only pieces whose status is ready
    are considered; a piece becomes findable a second or two after it is ready. Looks at up to 500
    pieces.
    """

    start_piece: nexusrpc.Operation[StartPieceInput, PieceRef]
    """Starts composing a new piece and returns at once, with status composing.

    Input: the grade (1 to 8) and keep_days (default 7). The composer chooses a key and time
    signature allowed at the grade, and writes 4 to 8 bars depending on it. Composing takes one to
    two minutes: poll get_piece until the piece is ready. The piece workflow is independent of the
    caller and joins the shared cache once ready. Each call is a new AI run, so prefer find_piece
    where a shared piece will do. A Nexus request delivered more than once starts only one piece.
    Raises an UNAVAILABLE handler error if no free name can be found.
    """

    get_piece: nexusrpc.Operation[GetPieceInput, GetPieceResult]
    """A piece's details (PieceResult), and its MusicXML once it is ready.

    Input: the piece's name and run ID, and include_musicxml (default true; false keeps a
    readiness poll small). Output: the piece, or no piece once it has been removed. It reads the
    exact run given, so a newer piece reusing the name is never returned by mistake. The MusicXML is
    MusicXML 4.0 score-partwise, one piano part on two staves, typically 20 to 50 KB.
    """

    keep_piece: nexusrpc.Operation[KeepPieceInput, KeepPieceResult]
    """Keeps a piece for keep_days (default 7) from now: call it each time a user opens the piece to play.

    Input: the piece's name and run ID, and keep_days. Output: kept, false once the piece has
    expired (or failed). Signals the piece's workflow and returns at once; the new expiry shows in
    get_piece a moment later. It never shortens a piece's life, so repeating it is harmless.
    """
