"""Checks that a generated MusicXML score is a playable piano sight-reading piece for its grade.

The agent's output is fed back to it with these messages when a check fails, so they say what is
wrong and where, in terms the model can act on.
"""

import re
import xml.etree.ElementTree as ET
from fractions import Fraction

from .grades import GRADE_SPECS, keys_for, time_signatures_for
from .models import PieceInfo

_FENCE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")
_MAX_ERRORS = 12


class InvalidScore(ValueError):
    pass


def extract_musicxml(text: str) -> str:
    """The MusicXML document in the model's reply, without code fences or surrounding prose."""
    text = _FENCE.sub("", text.strip())
    start = text.find("<?xml")
    if start < 0:
        start = text.find("<score-partwise")
    end = text.rfind("</score-partwise>")
    if start < 0 or end < 0:
        raise InvalidScore("Reply with one complete MusicXML score-partwise document and nothing else.")
    return text[start : end + len("</score-partwise>")]


def _beats(text: str | None) -> int:
    # Additive meters such as "3+2" count as their total.
    return sum(int(part) for part in (text or "").split("+"))


def validate_musicxml(xml: str, grade: int, legacy_grade_table: bool = False) -> PieceInfo:
    """Return what the score contains, or raise InvalidScore listing every problem found.

    legacy_grade_table checks keys and time signatures against the tables a piece started before
    GRADE_TABLE_PATCH was composed under (see grades.py)."""
    spec = GRADE_SPECS[grade]
    allowed_times = time_signatures_for(grade, legacy_grade_table)
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as err:
        raise InvalidScore(f"The MusicXML is not well-formed XML: {err}.") from err

    if root.tag != "score-partwise":
        raise InvalidScore(f'The root element must be <score-partwise>, not <{root.tag}>.')
    parts = root.findall("part")
    if len(parts) != 1:
        raise InvalidScore(f"Write exactly one <part> (the piano, on two staves); found {len(parts)}.")

    errors: list[str] = []
    title = (root.findtext("work/work-title") or root.findtext("movement-title") or "").strip()
    if not title:
        errors.append("Give the piece a title in <work><work-title>.")

    measures = parts[0].findall("measure")
    if not spec.min_bars <= len(measures) <= spec.max_bars:
        wanted = str(spec.min_bars) if spec.min_bars == spec.max_bars else f"{spec.min_bars} to {spec.max_bars}"
        errors.append(f"Grade {grade} needs {wanted} bars; the score has {len(measures)}.")

    divisions: Fraction | None = None
    beats = beat_type = None
    staves: int | None = None
    fifths: int | None = None
    mode: str | None = None
    first_time: str | None = None
    times_used: set[str] = set()
    used_staves: set[str] = set()

    for index, measure in enumerate(measures, start=1):
        label = f"Bar {measure.get('number', index)}"
        cursor = Fraction(0)
        ends: list[Fraction] = []
        for element in measure:
            if element.tag == "attributes":
                if (value := element.findtext("divisions")) is not None:
                    divisions = Fraction(value)
                if (value := element.findtext("staves")) is not None:
                    staves = int(value)
                if (key := element.find("key")) is not None and index == 1:
                    fifths = int(key.findtext("fifths", "0"))
                    mode = key.findtext("mode")
                if (time := element.find("time")) is not None:
                    beats, beat_type = _beats(time.findtext("beats")), int(time.findtext("beat-type", "0"))
                    signature = f"{beats}/{beat_type}"
                    times_used.add(signature)
                    first_time = first_time or signature
            elif element.tag == "note":
                if (staff := element.findtext("staff")) is not None:
                    used_staves.add(staff)
                if element.find("grace") is not None or element.find("chord") is not None:
                    continue
                duration = element.findtext("duration")
                if duration is None:
                    errors.append(f"{label}: every note and rest that is not a grace note needs a <duration>.")
                    continue
                cursor += Fraction(duration)
            elif element.tag == "backup":
                ends.append(cursor)
                cursor -= Fraction(element.findtext("duration", "0"))
                if cursor < 0:
                    errors.append(f"{label}: a <backup> goes back past the start of the bar.")
                    cursor = Fraction(0)
            elif element.tag == "forward":
                cursor += Fraction(element.findtext("duration", "0"))
        ends.append(cursor)

        if index == 1:
            missing = [
                name
                for name, value in (("divisions", divisions), ("key", fifths), ("time", beats), ("staves", staves))
                if value is None
            ]
            if missing:
                raise InvalidScore(f"Bar 1 must set {', '.join(missing)} in its <attributes>.")
        if not divisions or not beats or not beat_type:
            continue

        bar_length = Fraction(divisions * 4 * beats, beat_type)
        if measure.get("implicit") == "yes":
            # A pickup bar: every voice must stop at the same, shorter, point.
            if len(set(ends)) != 1 or ends[0] > bar_length:
                errors.append(f"{label}: every voice in the pickup bar must have the same length.")
        else:
            for end in ends:
                if end != bar_length:
                    errors.append(
                        f"{label}: a voice lasts {end} divisions but a {beats}/{beat_type} bar at "
                        f"{divisions} divisions per crotchet is {bar_length}. Each voice, on each staff, "
                        "must fill the bar exactly (use rests, or <forward> for a voice that is silent)."
                    )
        if len(errors) >= _MAX_ERRORS:
            break

    if staves != 2:
        errors.append("Write for piano on two staves: set <staves>2</staves> with a treble and a bass clef.")
    elif not {"1", "2"} <= used_staves:
        errors.append("Put notes on both staves, marking each note with <staff>1</staff> or <staff>2</staff>.")

    allowed_keys = keys_for(grade, legacy_grade_table)
    if fifths is not None and not any(
        key.fifths == fifths and (mode is None or key.mode == mode) for key in allowed_keys
    ):
        names = ", ".join(key.name for key in allowed_keys)
        errors.append(f"Grade {grade} pieces must be in one of these keys: {names}.")
    if disallowed := sorted(times_used - set(allowed_times)):
        errors.append(
            f"Time signature {', '.join(disallowed)} is not used at grade {grade}; "
            f"choose from {', '.join(allowed_times)}."
        )

    if errors:
        raise InvalidScore("Fix these problems in the score:\n- " + "\n- ".join(errors[:_MAX_ERRORS]))

    assert fifths is not None and first_time is not None
    return PieceInfo(title=title, key_fifths=fifths, key_mode=mode, time_signature=first_time, bars=len(measures))
