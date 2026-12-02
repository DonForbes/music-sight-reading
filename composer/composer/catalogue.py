"""Reading the pieces the composer has written, from their workflows' memos."""

from temporalio.client import Client

# How many recent titles a new piece is told to avoid; enough to stop repeats without a long prompt.
MAX_AVOID_TITLES = 30
# How many recent pieces are read to find them (a failed or still-composing piece has no title).
MAX_PIECES_READ = 200


async def recent_titles(client: Client, limit: int = MAX_AVOID_TITLES) -> list[str]:
    """The titles of the most recent pieces, newest first and without repeats.

    Each PieceWorkflow keeps its title in its memo once it is ready, so one listing finds them.
    Listings come back newest first. Called by whoever starts a piece, since workflow code can't
    list workflows.
    """
    titles: list[str] = []
    seen: set[str] = set()
    async for execution in client.list_workflows("WorkflowType = 'PieceWorkflow'", limit=MAX_PIECES_READ):
        title = (await execution.memo()).get("title")
        if isinstance(title, str) and title.strip() and title.casefold() not in seen:
            seen.add(title.casefold())
            titles.append(title)
            if len(titles) >= limit:
                break
    return titles
