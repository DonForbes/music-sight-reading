from random import Random

import pytest

from sight_reading.keys import GRADE_KEYS, LEGACY_GRADE_KEYS, accidental_in_key, available_keys, pick_key_signature
from sight_reading.models import Answer, Note, Scope, Settings
from sight_reading.notes import EXCLUDED_SPELLINGS, SCOPE_RANGES, is_correct, midi_for, pick_notes, recorded_answer


def key_with(fifths: int):
    """A key with this many sharps (or flats, if negative); six only exist in the legacy table, for
    tests started before it changed."""
    tables = (GRADE_KEYS, LEGACY_GRADE_KEYS)
    return next(k for table in tables for keys in table.values() for k in keys if k.fifths == fifths)


@pytest.mark.parametrize(
    ("scope", "low", "high"),
    [
        (Scope.BASS, ("G", 2), ("C", 4)),
        (Scope.TREBLE, ("C", 4), ("F", 5)),
        (Scope.ALTO, ("F", 3), ("G", 4)),
        (Scope.TENOR, ("D", 3), ("E", 4)),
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


def test_alto_scope_uses_the_alto_clef() -> None:
    assert {clef for _, _, clef in SCOPE_RANGES[Scope.ALTO]} == {"alto"}


def test_tenor_scope_uses_the_tenor_clef() -> None:
    assert {clef for _, _, clef in SCOPE_RANGES[Scope.TENOR]} == {"tenor"}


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
    key = pick_key_signature(settings, Random(42))
    assert key == pick_key_signature(settings, Random(42))
    assert pick_notes(settings, Random(42), key) == pick_notes(settings, Random(42), key)


def test_without_sharps_or_flats_there_is_no_key_and_notes_are_natural() -> None:
    settings = Settings(num_questions=20, scope=Scope.ALL)
    assert pick_key_signature(settings, Random(1)) is None
    assert all(n.accidental == "natural" for n in pick_notes(settings, Random(1)))


def test_keys_come_from_the_users_grade_and_below() -> None:
    names = lambda keys: {(k.tonic, k.tonic_accidental, k.mode) for k in keys}  # noqa: E731
    grade_1 = available_keys(Settings(grade_level=1, include_sharps=True))
    assert names(grade_1) == {("G", "natural", "major")}
    grade_3 = available_keys(Settings(grade_level=3, include_flats=True))
    assert names(grade_3) == {
        ("F", "natural", "major"),
        ("D", "natural", "minor"),
        ("G", "natural", "minor"),
        ("B", "flat", "major"),
        ("E", "flat", "major"),
    }
    # Grades 4 and 7 add no new scales; grade 8 completes the table.
    both = Settings(include_sharps=True, include_flats=True)
    at = lambda grade: available_keys(both.model_copy(update={"grade_level": grade}))  # noqa: E731
    assert at(4) == at(3) and at(7) == at(6)
    assert at(8) == [k for keys in GRADE_KEYS.values() for k in keys if k.fifths]
    assert max(abs(k.fifths) for k in at(8)) == 5


def test_tests_started_before_the_new_table_keep_the_old_scales() -> None:
    names = lambda keys: {(k.tonic, k.tonic_accidental, k.mode) for k in keys}  # noqa: E731
    grade_3 = Settings(grade_level=3, include_flats=True)
    assert ("C", "natural", "minor") in names(available_keys(grade_3, legacy=True))
    assert ("C", "natural", "minor") not in names(available_keys(grade_3))
    seed = Random(7)
    assert pick_key_signature(grade_3, Random(7), legacy=True) == pick_key_signature(grade_3, seed, legacy=True)


def test_only_sharp_or_flat_keys_as_selected() -> None:
    assert all(k.fifths > 0 for k in available_keys(Settings(include_sharps=True)))
    assert all(k.fifths < 0 for k in available_keys(Settings(include_flats=True)))
    both = available_keys(Settings(include_sharps=True, include_flats=True))
    assert any(k.fifths > 0 for k in both) and any(k.fifths < 0 for k in both)


@pytest.mark.parametrize(
    ("fifths", "sharps", "flats"),
    [(1, "F", ""), (3, "FCG", ""), (6, "FCGDAE", ""), (-1, "", "B"), (-4, "", "BEAD"), (-6, "", "BEADGC")],
)
def test_accidental_in_key(fifths: int, sharps: str, flats: str) -> None:
    key = key_with(fifths)
    for letter in "ABCDEFG":
        expected = "sharp" if letter in sharps else "flat" if letter in flats else "natural"
        assert accidental_in_key(key, letter) == expected, letter


@pytest.mark.parametrize("seed", range(20))
def test_notes_follow_the_key_signature(seed: int) -> None:
    settings = Settings(num_questions=20, scope=Scope.ALL, include_sharps=True, include_flats=True)
    key = pick_key_signature(settings, Random(seed))
    assert key is not None
    for n in pick_notes(settings, Random(seed), key):
        assert n.accidental == accidental_in_key(key, n.letter)
        assert (n.letter, n.accidental) not in EXCLUDED_SPELLINGS


@pytest.mark.parametrize(("fifths", "skipped"), [(6, "E"), (-6, "C")])
def test_keys_with_odd_spellings_skip_those_notes(fifths: int, skipped: str) -> None:
    key = key_with(fifths)
    settings = Settings(num_questions=20, scope=Scope.ALL)
    letters = {n.letter for seed in range(10) for n in pick_notes(settings, Random(seed), key)}
    assert letters == set("ABCDEFG") - {skipped}


def test_without_key_accidentals_are_random_and_never_odd_spellings() -> None:
    # Only reached when replaying tests started before key signatures existed.
    settings = Settings(num_questions=20, scope=Scope.ALL, include_sharps=True, include_flats=True)
    for seed in range(50):
        for n in pick_notes(settings, Random(seed)):
            assert (n.letter, n.accidental) not in EXCLUDED_SPELLINGS


def test_accidentals_without_a_key_mix_plain_notes_with_sharps_and_flats() -> None:
    settings = Settings(num_questions=20, scope=Scope.ALL, include_accidentals=True)
    notes = [n for seed in range(20) for n in pick_notes(settings, Random(seed))]
    assert {n.shown_accidental for n in notes} == {None, "sharp", "flat"}
    for n in notes:
        assert n.accidental == (n.shown_accidental or "natural")
        assert (n.letter, n.accidental) not in EXCLUDED_SPELLINGS


def test_accidentals_override_the_key_signature() -> None:
    key = next(k for k in GRADE_KEYS[1] if k.fifths == 1)  # G major: F sharp
    settings = Settings(num_questions=20, scope=Scope.ALL, include_sharps=True, include_accidentals=True)
    notes = [n for seed in range(20) for n in pick_notes(settings, Random(seed), key)]
    for n in notes:
        if n.shown_accidental is None:
            assert n.accidental == accidental_in_key(key, n.letter)
        else:
            assert n.accidental == n.shown_accidental != accidental_in_key(key, n.letter)
    assert {n.shown_accidental for n in notes if n.letter == "F"} == {None, "natural"}  # never F flat
    assert {n.shown_accidental for n in notes if n.letter == "D"} == {None, "sharp", "flat"}


def test_without_accidentals_no_sign_is_shown() -> None:
    settings = Settings(num_questions=20, scope=Scope.ALL, include_flats=True)
    key = pick_key_signature(settings, Random(1))
    assert all(n.shown_accidental is None for n in pick_notes(settings, Random(1), key))


def test_is_correct_requires_exact_spelling() -> None:
    note = Note(letter="C", accidental="sharp", octave=4, clef="treble")
    assert is_correct(note, Answer(letter="C", accidental="sharp"))
    assert not is_correct(note, Answer(letter="C"))
    assert not is_correct(note, Answer(letter="D", accidental="flat"))


@pytest.mark.parametrize(
    ("letter", "accidental", "octave", "midi"),
    [
        ("C", "natural", 4, 60),
        ("A", "natural", 4, 69),
        ("C", "natural", 2, 36),
        ("B", "natural", 5, 83),
        ("F", "sharp", 3, 54),
        ("G", "flat", 3, 54),
        ("E", "sharp", 4, 65),
        ("B", "sharp", 4, 72),
        ("C", "flat", 5, 71),
        ("C", "flat", 4, 59),
    ],
)
def test_midi_for(letter: str, accidental: str, octave: int, midi: int) -> None:
    assert midi_for(Note(letter=letter, accidental=accidental, octave=octave, clef="treble")) == midi


G_FLAT_4 = Note(letter="G", accidental="flat", octave=4, clef="treble")  # MIDI 66


def played(midi: int, letter: str = "F", accidental: str = "sharp") -> Answer:
    return Answer(letter=letter, accidental=accidental, played_midi=midi)


def test_played_notes_are_marked_by_pitch_so_any_spelling_counts() -> None:
    assert is_correct(G_FLAT_4, played(66))
    assert not is_correct(G_FLAT_4, played(67, "G", "natural"))
    # A button answer must still use the written spelling.
    assert not is_correct(G_FLAT_4, Answer(letter="F", accidental="sharp"))


def test_octave_must_match_unless_turned_off() -> None:
    assert not is_correct(G_FLAT_4, played(78))
    assert not is_correct(G_FLAT_4, played(54))
    assert is_correct(G_FLAT_4, played(78), require_octave=False)
    assert is_correct(G_FLAT_4, played(54), require_octave=False)
    assert not is_correct(G_FLAT_4, played(67, "G", "natural"), require_octave=False)


def test_correctly_played_note_is_recorded_with_the_written_spelling() -> None:
    assert recorded_answer(G_FLAT_4, played(66), correct=True) == Answer(letter="G", accidental="flat", played_midi=66)
    wrong = played(65, "F", "natural")
    assert recorded_answer(G_FLAT_4, wrong, correct=False) == wrong


def test_played_midi_must_be_on_a_piano() -> None:
    with pytest.raises(ValueError):
        played(20)
    with pytest.raises(ValueError):
        played(109)


def test_require_octave_defaults_on() -> None:
    assert Settings().require_octave
