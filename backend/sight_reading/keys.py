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


# The scales introduced at each grade; grades 6 to 8 add none.
GRADE_KEYS: dict[int, list[KeySignature]] = {
    1: [_key("C", 0), _key("G", 1), _key("F", -1), _key("Am", 0), _key("Dm", -1)],
    2: [_key("D", 2), _key("A", 3), _key("Em", 1), _key("Gm", -2)],
    3: [_key("B♭", -2), _key("E♭", -3), _key("Bm", 2), _key("Cm", -3)],
    4: [_key("B", 5), _key("F♯", 6), _key("A♭", -4), _key("F♯m", 3), _key("Fm", -4)],
    5: [_key("E", 4), _key("D♭", -5), _key("C♯m", 4), _key("G♯m", 5), _key("E♭m", -6), _key("B♭m", -5)],
}


def available_keys(settings: Settings) -> list[KeySignature]:
    """Keys from the user's grade and below that contain the accidentals they asked for."""
    return [
        key
        for grade, keys in GRADE_KEYS.items()
        if grade <= settings.grade_level
        for key in keys
        if (settings.include_sharps and key.fifths > 0) or (settings.include_flats and key.fifths < 0)
    ]


def pick_key_signature(settings: Settings, rng: Random) -> KeySignature | None:
    """A random key for the whole test, or None when neither sharps nor flats are included."""
    keys = available_keys(settings)
    return rng.choice(keys) if keys else None


def accidental_in_key(key: KeySignature, letter: Letter) -> Accidental:
    if letter in SHARP_ORDER[: max(key.fifths, 0)]:
        return "sharp"
    if letter in FLAT_ORDER[: max(-key.fifths, 0)]:
        return "flat"
    return "natural"
