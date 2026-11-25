"""Pure note-picking logic, deterministic for a given random source.

The workflow passes in ``workflow.random()`` so the same notes are produced
when the workflow is replayed.
"""

from random import Random

from .keys import accidental_in_key
from .models import Accidental, Answer, Clef, KeySignature, Note, Scope, Settings

LETTERS = ("C", "D", "E", "F", "G", "A", "B")
SIGNS: tuple[Accidental, ...] = ("natural", "sharp", "flat")

# Spellings that are theoretically valid but confusing for beginners. Some keys
# (F♯ major, E♭ minor) produce E♯ or C♭, so those stave positions are skipped.
EXCLUDED_SPELLINGS = {("E", "sharp"), ("B", "sharp"), ("C", "flat"), ("F", "flat")}


def _diatonic(letter: str, octave: int) -> int:
    return octave * 7 + LETTERS.index(letter)


def _span(low: str, high: str, clef: Clef | None = None) -> list[tuple[str, int, Clef]]:
    """Natural notes from ``low`` to ``high`` inclusive, e.g. ``_span("G2", "C4")``."""
    start = _diatonic(low[0], int(low[1:]))
    end = _diatonic(high[0], int(high[1:]))
    middle_c = _diatonic("C", 4)
    return [
        (LETTERS[n % 7], n // 7, clef or ("bass" if n < middle_c else "treble"))
        for n in range(start, end + 1)
    ]


# Bass "G to C" covers the bass stave (bottom line G2 up to middle C); treble
# "C to F" covers middle C up to the top line F5; alto covers its stave from the
# bottom line F3 to the top line G4, with middle C on the middle line; tenor
# covers its stave from D3 to E4, with middle C on the fourth line. Octave names follow the
# Helmholtz convention: great = C2, small = C3, one-lined = C4, two-lined = C5.
SCOPE_RANGES: dict[Scope, list[tuple[str, int, Clef]]] = {
    Scope.BASS: _span("G2", "C4", "bass"),
    Scope.TREBLE: _span("C4", "F5", "treble"),
    Scope.ALTO: _span("F3", "G4", "alto"),
    Scope.TENOR: _span("D3", "E4", "tenor"),
    Scope.BASS_TREBLE: _span("G2", "C4", "bass") + _span("C4", "F5", "treble"),
    Scope.GREAT_OCTAVE: _span("C2", "B2"),
    Scope.SMALL_OCTAVE: _span("C3", "B3"),
    Scope.ONE_LINED_OCTAVE: _span("C4", "B4"),
    Scope.TWO_LINED_OCTAVE: _span("C5", "B5"),
    Scope.ALL: _span("C2", "B5"),
}


def allowed_accidentals(settings: Settings) -> list[Accidental]:
    accidentals: list[Accidental] = ["natural"]
    if settings.include_sharps:
        accidentals.append("sharp")
    if settings.include_flats:
        accidentals.append("flat")
    return accidentals


def _with_accidentals(letter: str, octave: int, clef: Clef, key: KeySignature | None) -> list[Note]:
    """The plain note, plus the note with each sign that means something beside it.

    A sign repeating what the key signature (or its absence) already gives the note is left out,
    so a natural sign only appears on a note the key makes sharp or flat.
    """
    in_key = accidental_in_key(key, letter) if key is not None else "natural"
    notes = [Note(letter=letter, accidental=in_key, octave=octave, clef=clef)]
    notes += [
        Note(letter=letter, accidental=sign, octave=octave, clef=clef, shown_accidental=sign)
        for sign in SIGNS
        if sign != in_key
    ]
    return notes


def _candidates(settings: Settings, key: KeySignature | None) -> list[Note]:
    scope = SCOPE_RANGES[settings.scope]
    if settings.include_accidentals:
        notes = [note for letter, octave, clef in scope for note in _with_accidentals(letter, octave, clef, key)]
        return [n for n in notes if (n.letter, n.accidental) not in EXCLUDED_SPELLINGS]
    if key is not None:
        notes = [
            Note(letter=letter, octave=octave, clef=clef, accidental=accidental_in_key(key, letter))
            for letter, octave, clef in scope
        ]
        return [n for n in notes if (n.letter, n.accidental) not in EXCLUDED_SPELLINGS]
    # Tests started before key signatures were introduced picked accidentals at random.
    return [
        Note(letter=letter, octave=octave, clef=clef, accidental=accidental)
        for letter, octave, clef in scope
        for accidental in allowed_accidentals(settings)
        if (letter, accidental) not in EXCLUDED_SPELLINGS
    ]


def pick_notes(settings: Settings, rng: Random, key: KeySignature | None = None) -> list[Note]:
    """Pick ``settings.num_questions`` notes, dealt like a shuffled deck.

    With a key signature every stave position in the scope is a candidate and
    its sharp or flat comes from the key. With accidentals each position is also
    a candidate with each sign that can be drawn beside it. Every candidate is shown once before
    any is repeated; when the deck runs out it is reshuffled for another pass.
    The same note never appears twice in a row, including across passes.
    """
    candidates = _candidates(settings, key)
    notes: list[Note] = []
    while len(notes) < settings.num_questions:
        deck = candidates.copy()
        rng.shuffle(deck)
        if notes and deck[0] == notes[-1]:
            swap = rng.randrange(1, len(deck))
            deck[0], deck[swap] = deck[swap], deck[0]
        notes.extend(deck)
    return notes[: settings.num_questions]


SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
ALTERATION: dict[Accidental, int] = {"natural": 0, "sharp": 1, "flat": -1}


def midi_for(note: Note) -> int:
    """The note's MIDI number (middle C, C4, is 60). B♯4 is C5 and C♭4 is B3."""
    return 12 * (note.octave + 1) + SEMITONES[note.letter] + ALTERATION[note.accidental]


def answer_for(note: Note) -> Answer:
    return Answer(letter=note.letter, accidental=note.accidental)


def is_correct(note: Note, answer: Answer, require_octave: bool = True) -> bool:
    """Buttons must name the note as written; a played note must have the right pitch.

    Played notes are compared by pitch, so any spelling of the right key counts, and only by
    pitch class (any octave) when ``require_octave`` is off.
    """
    if answer.played_midi is None:
        return (answer.letter, answer.accidental) == (note.letter, note.accidental)
    difference = answer.played_midi - midi_for(note)
    return difference == 0 if require_octave else difference % 12 == 0


def recorded_answer(note: Note, answer: Answer, correct: bool) -> Answer:
    """A correctly played note is recorded with the written spelling (G♭ rather than F♯)."""
    if answer.played_midi is not None and correct:
        return answer_for(note).model_copy(update={"played_midi": answer.played_midi})
    return answer
