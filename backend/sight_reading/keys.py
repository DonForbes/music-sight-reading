"""Key signatures available at each grade, used to decide which notes are sharp or flat."""

from random import Random

from .models import Accidental, KeySignature, Letter, Settings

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
