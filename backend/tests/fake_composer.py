"""A stand-in for the composer's PieceWorkflow (composer/), speaking its wire format.

Kept apart from the test modules because the workflow sandbox re-imports the module that defines
a workflow, and the tests import the whole API.
"""

from datetime import timedelta

from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from sight_reading.pieces import PieceInfo, PieceRequest, PieceResult

MUSICXML = "<score-partwise/>"


@workflow.defn(name="PieceWorkflow")
class FakePieceWorkflow:
    @workflow.init
    def __init__(self, request: PieceRequest) -> None:
        self._request = request
        self._created_at = workflow.now()
        self._ready = False

    @workflow.run
    async def run(self, request: PieceRequest) -> None:
        workflow.upsert_memo({"grade": request.grade, "created_at": self._created_at.isoformat(), "status": "composing"})
        await workflow.wait_condition(lambda: self._ready)
        workflow.upsert_memo({"status": "ready", "title": f"Piece {request.name}"})
        await workflow.sleep(timedelta(days=request.keep_days))

    @workflow.signal
    def finish(self) -> None:
        self._ready = True

    @workflow.query
    def get_piece(self) -> PieceResult:
        return PieceResult(
            name=self._request.name,
            grade=self._request.grade,
            created_at=self._created_at,
            expires_at=self._created_at + timedelta(days=self._request.keep_days),
            status="ready" if self._ready else "composing",
            info=PieceInfo(title=f"Piece {self._request.name}", key_fifths=0, key_mode="major", time_signature="4/4", bars=8)
            if self._ready
            else None,
            musicxml=MUSICXML if self._ready else None,
        )
