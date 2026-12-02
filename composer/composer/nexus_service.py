"""The composer's Nexus service: how workflows in other namespaces find, start and read pieces.

Callers (the backend's UserWorkflow, in music-sight-reading) reach it through the Nexus endpoint
music-composer, which routes to this worker's task queue in the music-composer namespace. The
backend keeps its own copy of this contract in backend/sight_reading/composer_service.py; the
service name, operation names and field names must stay the same in both.
"""

import nexusrpc

from .models import FindPieceInput, FindPieceResult, GetPieceInput, GetPieceResult, PieceRef, StartPieceInput

SERVICE_NAME = "ComposerService"


@nexusrpc.service(name=SERVICE_NAME)
class ComposerService:
    # A ready piece at the grade that isn't in the exclude list, or none.
    find_piece: nexusrpc.Operation[FindPieceInput, FindPieceResult]
    # Starts composing a new piece and returns at once; poll get_piece until it is ready.
    start_piece: nexusrpc.Operation[StartPieceInput, PieceRef]
    # A piece's details, and its MusicXML once it is ready.
    get_piece: nexusrpc.Operation[GetPieceInput, GetPieceResult]
