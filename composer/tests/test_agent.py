"""The agent on its own, outside a workflow, where TemporalDurability leaves it a normal agent."""

from collections.abc import AsyncIterator

import pytest
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from composer.agent import OUTPUT_RETRIES, build_agent, grade_brief
from composer.models import ComposeRequest
from scores import grade_one_score

REQUEST = ComposeRequest(grade=1, name="ab3", key_name="C", key_fifths=0, key_mode="major", time_signature="4/4")


def scripted_model(*replies: str) -> tuple[FunctionModel, list[list[ModelMessage]]]:
    """A model that streams each reply in turn (repeating the last), recording what it was sent."""
    seen: list[list[ModelMessage]] = []

    async def stream(messages: list[ModelMessage], _info: AgentInfo) -> AsyncIterator[str]:
        seen.append(messages)
        reply = replies[min(len(seen), len(replies)) - 1]
        for start in range(0, len(reply), 200):
            yield reply[start : start + 200]

    return FunctionModel(stream_function=stream, model_name="scripted"), seen


def feedback(messages: list[ModelMessage]) -> str:
    """The validation feedback in the latest request: Pydantic AI sends it as a framed user prompt."""
    return "\n".join(str(getattr(part, "content", "")) for part in messages[-1].parts)


async def compose(model: FunctionModel) -> str:
    result = await build_agent(model).run(grade_brief(REQUEST), deps=REQUEST)
    return result.output


async def test_valid_score_is_returned_without_fences():
    model, _ = scripted_model(f"```xml\n{grade_one_score()}```")
    assert await compose(model) == grade_one_score().strip()


async def test_invalid_score_is_sent_back_to_the_model():
    model, seen = scripted_model(grade_one_score(bars=6), grade_one_score())
    await compose(model)
    assert len(seen) == 2
    assert "Grade 1 needs 4 bars; the score has 6" in feedback(seen[1])


async def test_wrong_key_is_sent_back_to_the_model():
    model, seen = scripted_model(grade_one_score(fifths=1), grade_one_score())
    await compose(model)
    assert "must be in C (+0 fifths)" in feedback(seen[1])


async def test_a_taken_title_is_sent_back_to_the_model():
    model, seen = scripted_model(grade_one_score(title="Morning Walk"), grade_one_score(title="Evening Song"))
    request = REQUEST.model_copy(update={"avoid_titles": ["MORNING WALK", "Rainy Day"]})

    result = await build_agent(model).run(grade_brief(request), deps=request)

    assert "<work-title>Evening Song</work-title>" in result.output
    assert 'The title "Morning Walk" is already taken' in feedback(seen[1])


async def test_gives_up_after_the_output_retries():
    model, seen = scripted_model("not music")
    with pytest.raises(UnexpectedModelBehavior):
        await compose(model)
    assert len(seen) == OUTPUT_RETRIES + 1


def test_brief_includes_earlier_grades_and_the_request():
    brief = grade_brief(REQUEST.model_copy(update={"grade": 3, "key_name": "E♭", "key_fifths": -3}))
    assert "grade 3 piece in E♭ (major, -3 fifths) in 4/4 time, 6 to 8 bars long" in brief
    assert "(grade 1) Each hand stays in one five-finger position" in brief
    assert "(grade 3) Pairs of semiquavers" in brief
    assert "(grade 4)" not in brief
    # The current table: Initial and grade 1 to 3 keys, and 3/8 but not 6/8 yet.
    assert "Keys used up to this grade: C, Dm, G, F, Am, D, Em, Gm, A, B♭, E♭, Bm." in brief
    assert "Time signatures used at this grade: 4/4, 2/4, 3/4, 3/8." in brief


def test_brief_for_a_legacy_piece_uses_the_old_tables():
    brief = grade_brief(REQUEST.model_copy(update={"grade": 3, "legacy_grade_table": True}))
    assert "Keys used up to this grade: C, G, F, Am, Dm, D, A, Em, Gm, B♭, E♭, Bm, Cm." in brief
    assert "Time signatures used at this grade: 2/4, 3/4, 4/4, 3/8, 6/8." in brief


def test_brief_gives_the_theme_and_the_titles_to_avoid():
    brief = grade_brief(
        REQUEST.model_copy(update={"theme": "a march for toy soldiers", "avoid_titles": ["Lantern Waltz", "Winter Lantern"]})
    )
    assert "Theme: a march for toy soldiers. Let the title and the character of the music" in brief
    assert "doesn't reuse their main words or images:\n- Lantern Waltz\n- Winter Lantern" in brief
    # Without either, the brief doesn't mention them.
    assert "Theme" not in grade_brief(REQUEST) and "already taken" not in grade_brief(REQUEST)
