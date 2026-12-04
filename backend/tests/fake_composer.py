"""A stand-in for the composer's Nexus service (composer/), keeping its pieces in memory.

Tests make its pieces ready or expire them directly. It implements the backend's copy of the
contract, so the tests also check that the backend speaks it correctly.
"""

import itertools
import uuid
from datetime import UTC, datetime, timedelta

from nexusrpc.handler import StartOperationContext, service_handler, sync_operation

from sight_reading.composer_service import (
    ComposerService,
    FindPieceInput,
    FindPieceResult,
    GetPieceInput,
    GetPieceResult,
    KeepPieceInput,
    KeepPieceResult,
    PieceInfo,
    PieceRef,
    PieceResult,
    StartPieceInput,
)

MUSICXML = "<score-partwise>" + "<!-- a long score -->" * 50 + "</score-partwise>"


@service_handler(service=ComposerService)
class FakeComposer:
    def __init__(self) -> None:
        self.pieces: dict[tuple[str, str], PieceResult] = {}
        self.started = 0
        # The name of each piece keep_piece was called for, in order.
        self.kept: list[str] = []
        self._names = (f"{n:03d}" for n in itertools.count())

    def finish(self, name: str) -> None:
        piece = self._by_name(name)
        piece.status = "ready"
        piece.info = PieceInfo(title=f"Piece {name}", key_fifths=0, key_mode="major", time_signature="3/4", bars=8)
        piece.musicxml = MUSICXML

    def fail(self, name: str) -> None:
        piece = self._by_name(name)
        piece.status = "failed"
        piece.error = "NoValidScore: the model gave no valid score"

    def expire(self, name: str) -> None:
        self.pieces = {key: piece for key, piece in self.pieces.items() if key[0] != name}

    def _by_name(self, name: str) -> PieceResult:
        return next(piece for (n, _), piece in self.pieces.items() if n == name)

    @sync_operation
    async def find_piece(self, _ctx: StartOperationContext, input: FindPieceInput) -> FindPieceResult:
        excluded = {(key.name, key.run_id) for key in input.exclude}
        for (name, run_id), piece in self.pieces.items():
            if piece.status == "ready" and piece.grade == input.grade and (name, run_id) not in excluded:
                return FindPieceResult(
                    piece=PieceRef(
                        name=name, run_id=run_id, grade=piece.grade, created_at=piece.created_at,
                        status=piece.status, title=piece.info.title if piece.info else None,
                    )
                )
        return FindPieceResult()

    @sync_operation
    async def start_piece(self, _ctx: StartOperationContext, input: StartPieceInput) -> PieceRef:
        self.started += 1
        name, run_id, now = next(self._names), str(uuid.uuid4()), datetime.now(UTC)
        self.pieces[(name, run_id)] = PieceResult(
            name=name, grade=input.grade, created_at=now, expires_at=now + timedelta(days=input.keep_days),
            status="composing",
        )
        return PieceRef(name=name, run_id=run_id, grade=input.grade, created_at=now, status="composing")

    @sync_operation
    async def get_piece(self, _ctx: StartOperationContext, input: GetPieceInput) -> GetPieceResult:
        piece = self.pieces.get((input.name, input.run_id))
        if piece is not None and not input.include_musicxml:
            piece = piece.model_copy(update={"musicxml": None})
        return GetPieceResult(piece=piece)

    @sync_operation
    async def keep_piece(self, _ctx: StartOperationContext, input: KeepPieceInput) -> KeepPieceResult:
        piece = self.pieces.get((input.name, input.run_id))
        if piece is None:
            return KeepPieceResult(kept=False)
        self.kept.append(input.name)
        piece.expires_at = max(piece.expires_at, datetime.now(UTC) + timedelta(days=input.keep_days))
        return KeepPieceResult(kept=True)
