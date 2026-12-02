"""Start a piece and fetch it, from the command line.

    composer start --grade 5 [--name ab3] [--keep-days 7] [--wait]
    composer get ab3 [-o piece.musicxml]
"""

import argparse
import asyncio
import json
import secrets
import sys
from pathlib import Path

from temporalio.client import Client
from temporalio.exceptions import WorkflowAlreadyStartedError

from . import config
from .catalogue import recent_titles
from .models import PIECE_NAME_ALPHABET, PieceRequest, PieceResult, PieceStatus, search_attributes_for, workflow_id_for
from .temporal import connect
from .workflows import PieceWorkflow


def random_name() -> str:
    return "".join(secrets.choice(PIECE_NAME_ALPHABET) for _ in range(3))


async def start(client: Client, grade: int, name: str | None, keep_days: int) -> str:
    """Start a piece; without a name, pick random ones until a free one turns up."""
    avoid_titles = await recent_titles(client)
    for _ in range(20):
        request = PieceRequest(grade=grade, name=name or random_name(), keep_days=keep_days, avoid_titles=avoid_titles)
        try:
            await client.start_workflow(
                PieceWorkflow.run,
                request,
                id=workflow_id_for(request.name),
                task_queue=config.task_queue(),
                search_attributes=search_attributes_for(grade),
            )
            return request.name
        except WorkflowAlreadyStartedError:
            if name:
                raise SystemExit(f"A piece called {name} is already running.") from None
    raise SystemExit("Could not find a free name; try again or pass --name.")


async def get(client: Client, name: str) -> PieceResult:
    return await client.get_workflow_handle(workflow_id_for(name)).query(PieceWorkflow.get_piece)


async def wait_until_done(client: Client, name: str) -> PieceResult:
    while (piece := await get(client, name)).status == PieceStatus.COMPOSING:
        await asyncio.sleep(5)
    return piece


def report(piece: PieceResult, output: Path | None) -> None:
    summary = piece.model_dump(mode="json", exclude={"musicxml"})
    print(json.dumps(summary, indent=2, ensure_ascii=False), file=sys.stderr)
    if piece.musicxml is None:
        return
    if output:
        output.write_text(piece.musicxml, encoding="utf-8")
        print(f"Wrote {output}", file=sys.stderr)
    else:
        print(piece.musicxml)


async def run(args: argparse.Namespace) -> None:
    client = await connect()
    if args.command == "start":
        name = await start(client, args.grade, args.name, args.keep_days)
        print(f"Started piece {name} (workflow {workflow_id_for(name)})", file=sys.stderr)
        if args.wait:
            report(await wait_until_done(client, name), args.output)
    else:
        report(await get(client, args.name), args.output)


def main() -> None:
    parser = argparse.ArgumentParser(prog="composer", description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)

    start_parser = commands.add_parser("start", help="compose a new piece")
    start_parser.add_argument("--grade", type=int, required=True, choices=range(1, 9))
    start_parser.add_argument("--name", help="three lower-case letters or digits; random if omitted")
    start_parser.add_argument("--keep-days", type=int, default=7, help="days to keep the piece (default 7)")
    start_parser.add_argument("--wait", action="store_true", help="wait for the piece, then print it")
    start_parser.add_argument("-o", "--output", type=Path, help="write the MusicXML here instead of stdout")

    get_parser = commands.add_parser("get", help="print a piece's details and MusicXML")
    get_parser.add_argument("name")
    get_parser.add_argument("-o", "--output", type=Path, help="write the MusicXML here instead of stdout")

    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
