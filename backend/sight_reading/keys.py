"""Key signatures available at each grade: they decide which notes are sharp or flat in Name the Note,
and they are the questions and answer buttons of Name the Key."""

from random import Random

from .models import Accidental, KeySignature, KeySignatureChoice, Letter, Settings

SHARP_ORDER: tuple[Letter, ...] = ("F", "C", "G", "D", "A", "E", "B")
FLAT_ORDER: tuple[Letter, ...] = ("B", "E", "A", "D", "G", "C", "F")


def _key(name: str, fifths: int) -> KeySignature:
    """``_key("B♭m", -5)`` is B♭ minor with five flats."""
    minor = name.endswith("m")
    tonic = name.removesuffix("m")
    accidental = {"♯": "sharp", "♭": "flat"}.get(tonic[1:], "natural")
    return KeySignature(
        tonic=tonic[0],
        tonic_accidental=accidental,
        mode="minor" if minor else "major",
        fifths=fifths,
    )


# The patch that moved tests to GRADE_KEYS. Tests started before it replay with LEGACY_GRADE_KEYS,
# so they are given the same notes, and judged the same way, as when they were played.
GRADE_KEYS_PATCH = "grade-keys-2026-12"

# The scales introduced at each grade (the same table as the composer's, composer/composer/grades.py).
# Grade 1 also covers the Initial level below it (C major and D minor). Grades 4 and 7 add none.
GRADE_KEYS: dict[int, list[KeySignature]] = {
    1: [_key("C", 0), _key("Dm", -1), _key("G", 1), _key("F", -1), _key("Am", 0)],
    2: [_key("D", 2), _key("Em", 1), _key("Gm", -2)],
    3: [_key("A", 3), _key("B♭", -2), _key("E♭", -3), _key("Bm", 2)],
    5: [_key("E", 4), _key("A♭", -4), _key("F♯m", 3), _key("Cm", -3)],
    6: [_key("C♯m", 4), _key("Fm", -4)],
    8: [_key("B", 5), _key("D♭", -5)],
}

# The scales before GRADE_KEYS_PATCH, for tests started under them.
LEGACY_GRADE_KEYS: dict[int, list[KeySignature]] = {
    1: [_key("C", 0), _key("G", 1), _key("F", -1), _key("Am", 0), _key("Dm", -1)],
    2: [_key("D", 2), _key("A", 3), _key("Em", 1), _key("Gm", -2)],
    3: [_key("B♭", -2), _key("E♭", -3), _key("Bm", 2), _key("Cm", -3)],
    4: [_key("B", 5), _key("F♯", 6), _key("A♭", -4), _key("F♯m", 3), _key("Fm", -4)],
    5: [_key("E", 4), _key("D♭", -5), _key("C♯m", 4), _key("G♯m", 5), _key("E♭m", -6), _key("B♭m", -5)],
}


def available_keys(settings: Settings, legacy: bool = False) -> list[KeySignature]:
    """Keys from the user's grade and below that contain the accidentals they asked for."""
    return [
        key
        for grade, keys in (LEGACY_GRADE_KEYS if legacy else GRADE_KEYS).items()
        if grade <= settings.grade_level
        for key in keys
        if (settings.include_sharps and key.fifths > 0) or (settings.include_flats and key.fifths < 0)
    ]


def pick_key_signature(settings: Settings, rng: Random, legacy: bool = False) -> KeySignature | None:
    """A random key for the whole test, or None when neither sharps nor flats are included."""
    keys = available_keys(settings, legacy)
    return rng.choice(keys) if keys else None


def accidental_in_key(key: KeySignature, letter: Letter) -> Accidental:
    if letter in SHARP_ORDER[: max(key.fifths, 0)]:
        return "sharp"
    if letter in FLAT_ORDER[: max(-key.fifths, 0)]:
        return "flat"
    return "natural"


# ----- Name the Key -----


def keys_up_to(grade: int) -> list[KeySignature]:
    """Every key of this grade and the grades below it, whatever accidentals the settings ask for."""
    return [key for g, keys in GRADE_KEYS.items() if g <= grade for key in keys]


def _choice_order(fifths: int) -> tuple[int, int]:
    # No signature first, then one sharp up to five, then one flat up to five.
    return (0 if fifths == 0 else 1 if fifths > 0 else 2, abs(fifths))


def key_choices(grade: int) -> list[KeySignatureChoice]:
    """The answer buttons: each key signature up to this grade, with the keys it is (major first)."""
    by_fifths: dict[int, list[KeySignature]] = {}
    for key in keys_up_to(grade):
        by_fifths.setdefault(key.fifths, []).append(key)
    return [
        KeySignatureChoice(fifths=fifths, keys=sorted(keys, key=lambda k: k.mode != "major"))
        for fifths, keys in sorted(by_fifths.items(), key=lambda item: _choice_order(item[0]))
    ]


def pick_key_questions(settings: Settings, rng: Random) -> list[KeySignature]:
    """A key for each question. Every signature of the grade comes up before any repeats, the same
    signature never comes twice in a row (when there is more than one), and each question shows
    one of that signature's keys at random."""
    choices = key_choices(settings.grade_level)
    questions: list[KeySignature] = []
    while len(questions) < settings.num_questions:
        round_ = choices[:]
        rng.shuffle(round_)
        if questions and len(round_) > 1 and round_[0].fifths == questions[-1].fifths:
            round_[0], round_[1] = round_[1], round_[0]
        questions += [rng.choice(choice.keys) for choice in round_]
    return questions[: settings.num_questions]
