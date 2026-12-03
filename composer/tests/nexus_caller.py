"""A workflow that calls the composer's Nexus service, as the backend's UserWorkflow does.

Kept apart from the test modules because the workflow sandbox re-imports the module that defines
a workflow.
"""

from datetime import timedelta

from pydantic import BaseModel
from temporalio import workflow

with workflow.unsafe.imports_passed_through():
    from composer.models import FindPieceInput, GetPieceInput, KeepPieceInput, PieceKey, StartPieceInput
    from composer.nexus_service import ComposerService


class CallerReport(BaseModel):
    name: str
    run_id: str
    started_status: str
    ready_title: str | None
    musicxml_length: int
    status_only_has_musicxml: bool
    found_when_not_excluded: str | None
    found_when_excluded: str | None
    expired_lookup_is_none: bool
    kept: bool
    expires_after_keep: str
    expired_kept: bool


@workflow.defn
class NexusCallerWorkflow:
    @workflow.run
    async def run(self, endpoint: str) -> CallerReport:
        composer = workflow.create_nexus_client(service=ComposerService, endpoint=endpoint)
        timeout = timedelta(seconds=30)
        started = await composer.execute_operation(
            ComposerService.start_piece, StartPieceInput(grade=1), schedule_to_close_timeout=timeout
        )
        key = PieceKey(name=started.name, run_id=started.run_id)
        while True:
            result = await composer.execute_operation(
                ComposerService.get_piece, GetPieceInput(**key.model_dump()), schedule_to_close_timeout=timeout
            )
            assert result.piece is not None
            if result.piece.status != "composing":
                break
            await workflow.sleep(timedelta(milliseconds=200))
        status_only = await composer.execute_operation(
            ComposerService.get_piece,
            GetPieceInput(**key.model_dump(), include_musicxml=False),
            schedule_to_close_timeout=timeout,
        )
        found = await composer.execute_operation(
            ComposerService.find_piece, FindPieceInput(grade=1), schedule_to_close_timeout=timeout
        )
        found_excluded = await composer.execute_operation(
            ComposerService.find_piece, FindPieceInput(grade=1, exclude=[key]), schedule_to_close_timeout=timeout
        )
        expired = await composer.execute_operation(
            ComposerService.get_piece,
            GetPieceInput(name="zzz", run_id="00000000-0000-0000-0000-000000000000"),
            schedule_to_close_timeout=timeout,
        )
        kept = await composer.execute_operation(
            ComposerService.keep_piece, KeepPieceInput(**key.model_dump(), keep_days=30), schedule_to_close_timeout=timeout
        )
        # The signal reaches the piece a moment after keep_piece returns.
        while True:
            after = await composer.execute_operation(
                ComposerService.get_piece,
                GetPieceInput(**key.model_dump(), include_musicxml=False),
                schedule_to_close_timeout=timeout,
            )
            assert after.piece is not None
            if after.piece.expires_at > result.piece.expires_at:
                break
            await workflow.sleep(timedelta(milliseconds=200))
        expired_kept = await composer.execute_operation(
            ComposerService.keep_piece,
            KeepPieceInput(name="zzz", run_id="00000000-0000-0000-0000-000000000000"),
            schedule_to_close_timeout=timeout,
        )
        return CallerReport(
            name=started.name,
            run_id=started.run_id,
            started_status=started.status,
            ready_title=result.piece.info.title if result.piece.info else None,
            musicxml_length=len(result.piece.musicxml or ""),
            status_only_has_musicxml=status_only.piece is not None and status_only.piece.musicxml is not None,
            found_when_not_excluded=found.piece.name if found.piece else None,
            found_when_excluded=found_excluded.piece.name if found_excluded.piece else None,
            expired_lookup_is_none=expired.piece is None,
            kept=kept.kept,
            expires_after_keep=str(after.piece.expires_at - after.piece.created_at),
            expired_kept=expired_kept.kept,
        )
