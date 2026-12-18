"""Name the Key: the answer buttons and the questions for each grade."""

from random import Random

import pytest

from sight_reading.keys import key_choices, keys_up_to, pick_key_questions
from sight_reading.models import Settings


def names(choice) -> list[str]:
    return [k.tonic + {"sharp": "♯", "flat": "♭"}.get(k.tonic_accidental, "") + ("m" if k.mode == "minor" else "") for k in choice.keys]


def test_grade_one_buttons_list_each_signature_with_its_keys() -> None:
    choices = key_choices(1)
    assert [c.fifths for c in choices] == [0, 1, -1]
    assert [names(c) for c in choices] == [["C", "Am"], ["G"], ["F", "Dm"]]


def test_buttons_are_cumulative_no_signature_then_sharps_then_flats() -> None:
    assert [c.fifths for c in key_choices(3)] == [0, 1, 2, 3, -1, -2, -3]
    # Grade 2 adds E minor to G major's signature, and D major and G minor of their own.
    assert names(next(c for c in key_choices(2) if c.fifths == 1)) == ["G", "Em"]
    assert [c.fifths for c in key_choices(8)] == [0, 1, 2, 3, 4, 5, -1, -2, -3, -4, -5]
    # Grades 4 and 7 add no keys.
    assert key_choices(4) == key_choices(3) and key_choices(7) == key_choices(6)


@pytest.mark.parametrize("grade", range(1, 9))
def test_questions_come_from_the_grade_and_below(grade: int) -> None:
    allowed = keys_up_to(grade)
    questions = pick_key_questions(Settings(grade_level=grade, num_questions=20), Random(grade))
    assert len(questions) == 20
    assert all(q in allowed for q in questions)


@pytest.mark.parametrize("seed", range(20))
def test_every_signature_before_repeats_and_never_twice_in_a_row(seed: int) -> None:
    settings = Settings(grade_level=5, num_questions=20)
    questions = pick_key_questions(settings, Random(seed))
    signatures = len(key_choices(5))
    assert len({q.fifths for q in questions[:signatures]}) == signatures
    assert all(a.fifths != b.fifths for a, b in zip(questions, questions[1:]))


def test_questions_are_deterministic_for_replay() -> None:
    settings = Settings(grade_level=6, num_questions=12)
    assert pick_key_questions(settings, Random(3)) == pick_key_questions(settings, Random(3))
