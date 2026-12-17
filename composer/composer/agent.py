"""The Pydantic AI agent that writes a piece, made durable with Pydantic AI's Temporal integration.

TemporalDurability runs each model request as a Temporal activity; the agent loop, its instructions
and the output validator run as workflow code, so they must stay deterministic (no I/O, no clock).
"""

from collections.abc import AsyncIterable
from datetime import timedelta

from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.durable_exec.temporal import TemporalDurability
from pydantic_ai.messages import AgentStreamEvent
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from temporalio.common import RetryPolicy
from temporalio.workflow import ActivityConfig

from . import config
from .grades import GRADE_SPECS, keys_for, time_signatures_for
from .models import ComposeRequest
from .musicxml import extract_musicxml, validate_musicxml

# Part of every generated activity's name: don't rename it while pieces may still be composing.
AGENT_NAME = "composer"

INSTRUCTIONS = """\
You compose original, short piano pieces used as sight-reading tests for students preparing for \
ABRSM piano exams. The student sees the piece for the first time and plays it after a short look, \
so it must be exactly as hard as the grade asks: no harder, and no easier.

Musical requirements:
- Write original music. Do not quote or adapt existing pieces.
- Use the key, time signature and grade given in the request.
- Write a complete musical sentence: a clear opening idea, a little development, and a cadence in \
the home key at the end. Phrases should be regular (usually two or four bars).
- Keep it playable: no more than an octave in either hand, sensible fingering, and hand positions \
that suit the grade.
- Mark a tempo (e.g. Andante, Moderato, Allegretto) and the dynamics and articulation the grade allows.

MusicXML requirements (MusicXML 4.0, score-partwise):
- Include a <work><work-title> with a short, evocative title drawn from the theme you are given, and \
an <identification> with \
<creator type="composer">Sight Reading</creator>.
- Exactly one <part> named "Piano" on two staves. Bar 1's <attributes> must set <divisions>, \
<key> (with <fifths> and <mode>), <time>, <staves>2</staves>, a G clef on line 2 for staff 1 and an \
F clef on line 4 for staff 2.
- Choose <divisions> so every duration is a whole number (e.g. 12 per crotchet if there are triplets).
- In every bar, write the right hand (staff 1) first, then a <backup> of the whole bar, then the left \
hand (staff 2). Each voice on each staff must add up to exactly one bar; fill silences with rests, \
or <forward> for an extra voice that is silent. Use voices 1-2 on staff 1 and 5-6 on staff 2.
- Every note has <pitch> (or <rest/>), <duration>, <voice>, <type> and <staff>. Chord notes after the \
first carry <chord/>. <alter> always gives the sounding pitch, including sharps and flats from the \
key signature; add an <accidental> only where one is printed.
- Use <tie>/<tied> for ties, <slur> for slurs, <direction> for dynamics, tempo and pedal marks.
- End with a final barline (<barline location="right"><bar-style>light-heavy</bar-style></barline>).

Reply with the MusicXML document only: no explanation and no code fences. If you are told the score \
has problems, reply with the whole corrected document.
"""

# Temporal retries failed model requests, so the provider SDK shouldn't retry on its own as well.
# Requests are streamed (see _drain_events), so a large max_tokens doesn't hit the SDKs' limits on
# non-streaming requests.
MODEL_SETTINGS = ModelSettings(max_retries=0, max_tokens=64_000, thinking="high", timeout=600)
# How many times the agent may send a score back to the model to fix it, within one run.
OUTPUT_RETRIES = 4
# One model request; a high-effort reply with a full score can take several minutes. Errors that
# another attempt can't fix (a rejected key or request, an exhausted quota) are never retried.
MODEL_ACTIVITY_CONFIG = ActivityConfig(
    start_to_close_timeout=timedelta(minutes=15),
    retry_policy=RetryPolicy(
        initial_interval=timedelta(seconds=10),
        backoff_coefficient=2.0,
        maximum_interval=timedelta(minutes=5),
        maximum_attempts=5,
    ),
)


async def _drain_events(_ctx: RunContext[ComposeRequest], events: AsyncIterable[AgentStreamEvent]) -> None:
    """Runs inside the model activity. Having a handler makes the request stream; the events aren't needed."""
    async for _ in events:
        pass


def grade_brief(request: ComposeRequest) -> str:
    spec = GRADE_SPECS[request.grade]
    bars = str(spec.min_bars) if spec.min_bars == spec.max_bars else f"{spec.min_bars} to {spec.max_bars}"
    lines = [
        f"Compose a grade {request.grade} piece in {request.key_name} "
        f"({request.key_mode}, {request.key_fifths:+d} fifths) in {request.time_signature} time, {bars} bars long.",
        "",
    ]
    if request.theme:
        lines += [
            f"Theme: {request.theme}. Let the title and the character of the music (tempo, mood, articulation) "
            "come from it.",
            "",
        ]
    if request.avoid_titles:
        lines += [
            "These titles are already taken by other pieces. Choose a title that is not one of them and that "
            "doesn't reuse their main words or images:",
            *(f"- {title}" for title in request.avoid_titles),
            "",
        ]
    lines += [
        "Allowed at this grade, in addition to everything from earlier grades:",
    ]
    for grade in range(1, request.grade + 1):
        lines += [f"- (grade {grade}) {feature}" for feature in GRADE_SPECS[grade].features]
    lines += [
        "",
        f"Keys used up to this grade: {', '.join(key.name for key in keys_for(request.grade, request.legacy_grade_table))}.",
        f"Time signatures used at this grade: {', '.join(time_signatures_for(request.grade, request.legacy_grade_table))}.",
        "Avoid anything introduced only at a later grade.",
    ]
    return "\n".join(lines)


def build_agent(model: Model | str) -> Agent[ComposeRequest, str]:
    agent = Agent(
        model,
        name=AGENT_NAME,
        deps_type=ComposeRequest,
        output_type=str,
        instructions=INSTRUCTIONS,
        model_settings=MODEL_SETTINGS,
        retries={"output": OUTPUT_RETRIES},
        # Build the provider when the first request runs, not at import, so the worker starts (and
        # pieces fail with a clear error) when the API key is missing.
        defer_model_check=True,
        capabilities=[
            TemporalDurability(event_stream_handler=_drain_events, model_activity_config=MODEL_ACTIVITY_CONFIG)
        ],
    )

    @agent.output_validator
    def check_score(ctx: RunContext[ComposeRequest], output: str) -> str:
        try:
            xml = extract_musicxml(output)
            info = validate_musicxml(xml, ctx.deps.grade, ctx.deps.legacy_grade_table)
        except ValueError as err:
            raise ModelRetry(str(err)) from err
        taken = {title.strip().casefold() for title in ctx.deps.avoid_titles}
        if info.title.strip().casefold() in taken:
            raise ModelRetry(f'The title "{info.title}" is already taken by another piece: give this one a new title.')
        if (info.key_fifths, info.time_signature) != (ctx.deps.key_fifths, ctx.deps.time_signature):
            raise ModelRetry(
                f"The piece must be in {ctx.deps.key_name} ({ctx.deps.key_fifths:+d} fifths) and "
                f"{ctx.deps.time_signature} time; it is in {info.key_fifths:+d} fifths and {info.time_signature}."
            )
        return xml

    return agent


# Built at import so the worker can register its activities before any workflow runs.
composer_agent = build_agent(config.model_name())
