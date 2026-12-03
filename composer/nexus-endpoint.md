# music-composer: sight-reading pieces

Short, original piano pieces for sight-reading practice, written by an AI composer and checked against the ABRSM piano grade they are for. Each piece is a `PieceWorkflow` in the `music-composer` namespace; this endpoint is the only way other namespaces reach them.

- **Endpoint:** `music-composer`, routing to the task queue `music-composer` in the namespace `music-composer` (`music-composer.<account>` on Temporal Cloud). On Temporal Cloud only `music-sight-reading` may call it.
- **Service:** `ComposerService`, with four operations: `find_piece`, `start_piece`, `get_piece` and `keep_piece`.
- **Source:** the contract is in `composer/composer/nexus_service.py` and its types in `composer/composer/models.py`.

## How to use it

All four operations are **synchronous**: each answers within a second or two and none waits for a piece to be composed. To get a new piece, call `start_piece`, then call `get_piece` every few seconds until its `status` is `ready` (composing usually takes one to two minutes). To share pieces between users, call `find_piece` first and only start a new piece when it finds none. Each time a user opens a piece to play, call `keep_piece` so it stays available.

Inputs and outputs are JSON objects with snake_case field names. Times are ISO 8601 in UTC. Optional fields may be omitted from inputs and may be `null` in outputs.

A piece is identified by its **name and run ID** together. Names are three lower-case letters or digits (`^[a-z0-9]{3}$`) and are reused once a piece expires; run IDs never are. Keep both to fetch a piece again later.

Pieces are kept for `keep_days` (default 7) after they are started, whatever happens to the caller, and for `keep_days` again from each `keep_piece` call. Any caller may be given any ready piece. Once that time is up a piece's workflow completes, `find_piece` no longer returns it, and once Temporal has deleted its history `get_piece` returns `"piece": null`.

## Types

**PieceKey**: one piece exactly.

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | The piece's three-character name. Its workflow ID is `piece-<name>`. |
| `run_id` | string | The piece workflow's run ID. |

**PieceRef**: a piece's index entry; a PieceKey plus:

| Field | Type | Meaning |
| --- | --- | --- |
| `grade` | integer, 1 to 8 | The ABRSM piano grade it was written for. |
| `created_at` | datetime | When the piece was started. |
| `status` | `composing`, `ready` or `failed` | Its status when the operation ran. |
| `title` | string or null | Its title, once it is ready. |

**PieceResult**: everything about a piece.

| Field | Type | Meaning |
| --- | --- | --- |
| `name` | string | The piece's name. |
| `grade` | integer, 1 to 8 | Its grade. |
| `created_at`, `expires_at` | datetime | When it was started, and when it will be removed (moved on by `keep_piece`). |
| `status` | `composing`, `ready` or `failed` | `failed` means the AI could not write a valid score; `error` says why. |
| `info` | object or null | Once ready: `title`, `key_fifths` (sharps positive, flats negative), `key_mode` (`major` or `minor`), `time_signature` (e.g. `"3/4"`) and `bars` (4 to 8). |
| `musicxml` | string or null | The score as MusicXML 4.0 (`score-partwise`): one piano part on two staves. Only once ready, and only when asked for. Typically 20 to 50 KB. |
| `model` | string or null | The AI model that wrote it, e.g. `anthropic:claude-opus-5-5`. |
| `error` | string or null | Why composing failed. |

## Operations

### find_piece

A ready piece at a grade that the caller hasn't seen, chosen at random from the pieces in the cache.

- **Input:** `{"grade": 5, "exclude": [{"name": "k3p", "run_id": "…"}]}`. `grade` is required (1 to 8). `exclude` lists the pieces to leave out, usually every piece the user has already been given; it defaults to none.
- **Output:** `{"piece": PieceRef}`, or `{"piece": null}` when there is no such piece.
- **Notes:** It only considers pieces whose status is `ready`; pieces still being composed are never returned. A piece becomes findable a second or two after it is ready. It looks at up to 500 pieces.

### start_piece

Starts composing a new piece and returns at once.

- **Input:** `{"grade": 5, "keep_days": 7}`. `grade` is required (1 to 8); `keep_days` defaults to 7 and must be at least 1.
- **Output:** a PieceRef with `status` `"composing"`.
- **Notes:** The composer chooses the key and time signature from those allowed at the grade, and writes 4 bars at grade 1, 4 to 6 at grade 2, 6 to 8 at grade 3 and 8 from grade 4. It also picks a random theme (such as "a march for toy soldiers") that sets the title and character of the music, and it is given the titles of the 30 most recent pieces to avoid, so titles don't repeat. The piece workflow is not tied to the caller: it lives its full `keep_days` and becomes available to `find_piece` once ready. Each call is a new AI run, which costs money, so prefer `find_piece` where a shared piece will do. A Nexus request delivered more than once starts only one piece.
- **Errors:** an `UNAVAILABLE` handler error if no free name could be found (try again).

### get_piece

A piece's details, and its MusicXML once it is ready.

- **Input:** `{"name": "k3p", "run_id": "…", "include_musicxml": true}`. `include_musicxml` defaults to `true`; set it to `false` when polling for readiness, to keep the response small.
- **Output:** `{"piece": PieceResult}`, or `{"piece": null}` once the piece has been removed.
- **Notes:** It reads the exact run given, so a newer piece that has reused the name is never returned by mistake.

### keep_piece

Keeps a piece for another `keep_days` from now. Call it each time a user opens the piece to play.

- **Input:** `{"name": "k3p", "run_id": "…", "keep_days": 7}`. `keep_days` defaults to 7 and must be at least 1.
- **Output:** `{"kept": true}`, or `{"kept": false}` once the piece has expired or failed.
- **Notes:** It sends the piece's workflow a `keep` signal and returns at once; `get_piece` shows the new `expires_at` a moment later. It never shortens a piece's life, so calling it again is harmless. Because pieces are shared, keeping one keeps it for every caller.

## Example (Python, from a workflow)

```python
composer = workflow.create_nexus_client(service=ComposerService, endpoint="music-composer")
found = await composer.execute_operation(
    ComposerService.find_piece, FindPieceInput(grade=5, exclude=seen), schedule_to_close_timeout=timedelta(seconds=30)
)
piece = found.piece or await composer.execute_operation(
    ComposerService.start_piece, StartPieceInput(grade=5), schedule_to_close_timeout=timedelta(seconds=30)
)
result = await composer.execute_operation(
    ComposerService.get_piece,
    GetPieceInput(name=piece.name, run_id=piece.run_id),
    schedule_to_close_timeout=timedelta(seconds=30),
)
```

Temporal records every Nexus result in the calling workflow's history, including any MusicXML returned, so a caller that fetches scores often should continue-as-new to keep its history small.
