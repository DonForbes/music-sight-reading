"""What a sight-reading test at each piano grade may contain.

This is a paraphrase of the usual progression of ABRSM piano sight-reading tests, not ABRSM's own
text: check it against the current syllabus. Each grade includes everything from the grades below
it, at a slightly harder level. The keys follow the scales the backend introduces at each grade
(backend/sight_reading/keys.py), so a piece never uses a key the trainer hasn't covered yet.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Key:
    name: str
    fifths: int
    mode: str  # "major" or "minor"


def _key(name: str, fifths: int) -> Key:
    return Key(name=name, fifths=fifths, mode="minor" if name.endswith("m") else "major")


# The keys introduced at each grade; grades 6 to 8 add none.
GRADE_KEYS: dict[int, list[Key]] = {
    1: [_key("C", 0), _key("G", 1), _key("F", -1), _key("Am", 0), _key("Dm", -1)],
    2: [_key("D", 2), _key("A", 3), _key("Em", 1), _key("Gm", -2)],
    3: [_key("B♭", -2), _key("E♭", -3), _key("Bm", 2), _key("Cm", -3)],
    4: [_key("B", 5), _key("F♯", 6), _key("A♭", -4), _key("F♯m", 3), _key("Fm", -4)],
    5: [_key("E", 4), _key("D♭", -5), _key("C♯m", 4), _key("G♯m", 5), _key("E♭m", -6), _key("B♭m", -5)],
}


@dataclass(frozen=True)
class GradeSpec:
    grade: int
    min_bars: int
    max_bars: int
    time_signatures: tuple[str, ...]
    # Introduced at this grade, on top of everything from the grades below.
    features: tuple[str, ...]


GRADE_SPECS: dict[int, GradeSpec] = {
    spec.grade: spec
    for spec in (
        GradeSpec(
            grade=1,
            min_bars=4,
            max_bars=4,
            time_signatures=("2/4", "3/4", "4/4"),
            features=(
                "Each hand stays in one five-finger position for the whole piece; no thumb-unders or shifts.",
                "Mostly one hand at a time: the melody passes between the hands, with at most a held note "
                "in the other hand. No chords.",
                "Note values: semibreve, dotted minim, minim, crotchet, and pairs of quavers used sparingly. "
                "Crotchet and minim rests.",
                "No accidentals other than the raised leading note in a minor key.",
                "Dynamics f and p only. Simple slurs over two to four notes.",
                "Stepwise movement with small leaps of a third.",
            ),
        ),
        GradeSpec(
            grade=2,
            min_bars=4,
            max_bars=6,
            time_signatures=("2/4", "3/4", "4/4"),
            features=(
                "Hands together, the left hand mostly in longer notes under a right-hand melody.",
                "Occasional two-note chords in the left hand.",
                "Dotted crotchet followed by a quaver; tied notes across a beat.",
                "Staccato and legato contrasted; mf and mp; crescendo and diminuendo hairpins.",
                "Leaps of up to a fifth within a hand position; one small change of hand position.",
            ),
        ),
        GradeSpec(
            grade=3,
            min_bars=6,
            max_bars=8,
            time_signatures=("2/4", "3/4", "4/4", "3/8", "6/8"),
            features=(
                "Hands together with some independence: both hands can move at the same time.",
                "Changes of hand position during the piece, and simple accidentals (chromatic passing notes).",
                "Pairs of semiquavers; quaver rests; simple compound-time rhythms in 6/8.",
                "Two-note chords in either hand; accents; tenuto.",
                "pp and ff may appear; rit. at the end.",
            ),
        ),
        GradeSpec(
            grade=4,
            min_bars=8,
            max_bars=8,
            time_signatures=("2/4", "3/4", "4/4", "3/8", "6/8"),
            features=(
                "Three-note chords in the left hand; a melody that moves into the left hand.",
                "Groups of four semiquavers; dotted quaver and semiquaver; quaver triplets.",
                "Gentle syncopation across the beat.",
                "Ledger lines above and below each stave.",
                "Changes of tempo such as rit. and a tempo; pause marks.",
            ),
        ),
        GradeSpec(
            grade=5,
            min_bars=8,
            max_bars=8,
            time_signatures=("2/4", "3/4", "4/4", "3/8", "6/8", "9/8", "2/2"),
            features=(
                "Short stretches of two voices in one hand (one held note under or over moving notes).",
                "Semiquaver scale and arpeggio figures; more chromatic notes.",
                "Changes of clef within a hand (bass clef in the right hand or treble in the left).",
                "Pedal markings.",
                "Wider leaps, up to an octave.",
            ),
        ),
        GradeSpec(
            grade=6,
            min_bars=8,
            max_bars=8,
            time_signatures=("2/4", "3/4", "4/4", "3/8", "6/8", "9/8", "12/8", "2/2", "5/4"),
            features=(
                "Independent, contrapuntal writing between the hands.",
                "Octaves and full four-note chords.",
                "Acciaccaturas and simple ornaments.",
                "Duplets in compound time; triplets in simple time.",
                "A change of key feeling or modulation to a related key, shown with accidentals.",
            ),
        ),
        GradeSpec(
            grade=7,
            min_bars=8,
            max_bars=8,
            time_signatures=("2/4", "3/4", "4/4", "3/8", "6/8", "9/8", "12/8", "2/2", "5/4", "5/8", "7/8"),
            features=(
                "A change of time signature during the piece.",
                "Spread chords and wide-ranging left-hand accompaniment figures.",
                "Three voices shared between the hands.",
                "Demisemiquavers in slow tempos; more complex syncopation.",
                "Frequent chromatic harmony.",
            ),
        ),
        GradeSpec(
            grade=8,
            min_bars=8,
            max_bars=8,
            time_signatures=("2/4", "3/4", "4/4", "3/8", "6/8", "9/8", "12/8", "2/2", "5/4", "5/8", "7/8"),
            features=(
                "Any texture: chordal, contrapuntal, or melody with a busy accompaniment.",
                "Cross-rhythms such as three against two between the hands.",
                "Wide leaps across the keyboard and hands crossing.",
                "Dense chromaticism, ornaments, and detailed articulation, dynamics and pedalling.",
                "Changes of mood and tempo within the piece.",
            ),
        ),
    )
}


def keys_for(grade: int) -> list[Key]:
    """Every key from this grade and the grades below it."""
    return [key for g, keys in GRADE_KEYS.items() if g <= grade for key in keys]
