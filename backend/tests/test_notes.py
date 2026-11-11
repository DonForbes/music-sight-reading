from random import Random

import pytest

from sight_reading.models import Answer, Note, Scope, Settings
from sight_reading.notes import EXCLUDED_SPELLINGS, SCOPE_RANGES, is_correct, pick_notes


@pytest.mark.parametrize(
    ("scope", "low", "high"),
    [
        (Scope.BASS, ("G", 2), ("C", 4)),
        (Scope.TREBLE, ("C", 4), ("F", 5)),
        (Scope.GREAT_OCTAVE, ("C", 2), ("B", 2)),
        (Scope.SMALL_OCTAVE, ("C", 3), ("B", 3)),
        (Scope.ONE_LINED_OCTAVE, ("C", 4), ("B", 4)),
        (Scope.TWO_LINED_OCTAVE, ("C", 5), ("B", 5)),
        (Scope.ALL, ("C", 2), ("B", 5)),
    ],
)
def test_scope_ranges(scope: Scope, low: tuple[str, int], high: tuple[str, int]) -> None:
    notes = SCOPE_RANGES[scope]
    assert notes[0][:2] == low
    assert notes[-1][:2] == high


def test_bass_treble_puts_middle_c_on_both_staves() -> None:
    middle_cs = [clef for letter, octave, clef in SCOPE_RANGES[Scope.BASS_TREBLE] if (letter, octave) == ("C", 4)]
    assert sorted(middle_cs) == ["bass", "treble"]


def test_clef_follows_middle_c_in_octave_scopes() -> None:
    for letter, octave, clef in SCOPE_RANGES[Scope.ALL]:
        assert clef == ("bass" if octave < 4 else "treble"), (letter, octave)


def test_pick_notes_count_and_no_repeats() -> None:
    settings = Settings(num_questions=20, scope=Scope.GREAT_OCTAVE)
    notes = pick_notes(settings, Random(1))
    assert len(notes) == 20
    assert all(a != b for a, b in zip(notes, notes[1:]))
    assert all(n.accidental == "natural" for n in notes)


@pytest.mark.parametrize("seed", range(20))
def test_pick_notes_shows_every_note_before_repeating(seed: int) -> None:
    # Great octave naturals: 7 candidates, so 20 questions is 2 full passes plus 6.
    settings = Settings(num_questions=20, scope=Scope.GREAT_OCTAVE)
    notes = pick_notes(settings, Random(seed))
    keys = [(n.letter, n.accidental, n.octave, n.clef) for n in notes]
    passes = [keys[i : i + 7] for i in range(0, len(keys), 7)]
    for chunk in passes:
        assert len(set(chunk)) == len(chunk)
    assert all(len(set(chunk)) == 7 for chunk in passes[:-1])
    assert all(a != b for a, b in zip(keys, keys[1:]))


def test_pick_notes_is_deterministic() -> None:
    settings = Settings(include_sharps=True, include_flats=True)
    assert pick_notes(settings, Random(42)) == pick_notes(settings, Random(42))


def test_accidentals_only_when_enabled_and_never_odd_spellings() -> None:
    settings = Settings(num_questions=20, scope=Scope.ALL, include_sharps=True)
    seen = {n.accidental for seed in range(20) for n in pick_notes(settings, Random(seed))}
    assert seen == {"natural", "sharp"}

    settings = Settings(num_questions=20, scope=Scope.ALL, include_sharps=True, include_flats=True)
    for seed in range(50):
        for n in pick_notes(settings, Random(seed)):
            assert (n.letter, n.accidental) not in EXCLUDED_SPELLINGS


def test_is_correct_requires_exact_spelling() -> None:
    note = Note(letter="C", accidental="sharp", octave=4, clef="treble")
    assert is_correct(note, Answer(letter="C", accidental="sharp"))
    assert not is_correct(note, Answer(letter="C"))
    assert not is_correct(note, Answer(letter="D", accidental="flat"))
