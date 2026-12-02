"""Builds small, valid MusicXML scores for the tests to start from and break."""

from textwrap import dedent


def note(step: str, octave: int, duration: int, note_type: str, staff: int, voice: int, chord: bool = False) -> str:
    return (
        f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step><octave>{octave}</octave></pitch>"
        f"<duration>{duration}</duration><voice>{voice}</voice><type>{note_type}</type><staff>{staff}</staff></note>"
    )


def measure(number: int, body: str, attributes: str = "", implicit: bool = False) -> str:
    flag = ' implicit="yes"' if implicit else ""
    return f'<measure number="{number}"{flag}>{attributes}{body}</measure>'


def attributes(fifths: int = 0, mode: str = "major", beats: int = 4, beat_type: int = 4, staves: int = 2) -> str:
    clefs = '<clef number="1"><sign>G</sign><line>2</line></clef>'
    if staves == 2:
        clefs += '<clef number="2"><sign>F</sign><line>4</line></clef>'
    return (
        f"<attributes><divisions>1</divisions><key><fifths>{fifths}</fifths><mode>{mode}</mode></key>"
        f"<time><beats>{beats}</beats><beat-type>{beat_type}</beat-type></time>"
        f"<staves>{staves}</staves>{clefs}</attributes>"
    )


def four_four_bar() -> str:
    """Four crotchets in the right hand over a semibreve in the left."""
    right = "".join(note(step, 4, 1, "quarter", 1, 1) for step in "CDEF")
    return right + "<backup><duration>4</duration></backup>" + note("C", 3, 4, "whole", 2, 5)


def score(measures: list[str], title: str = "Morning Walk") -> str:
    return dedent(f"""\
        <?xml version="1.0" encoding="UTF-8"?>
        <score-partwise version="4.0">
          <work><work-title>{title}</work-title></work>
          <part-list><score-part id="P1"><part-name>Piano</part-name></score-part></part-list>
          <part id="P1">{''.join(measures)}</part>
        </score-partwise>
        """)


def grade_one_score(bars: int = 4, title: str = "Morning Walk", **attrs) -> str:
    return score(
        [measure(n, four_four_bar(), attributes(**attrs) if n == 1 else "") for n in range(1, bars + 1)], title=title
    )


def simple_score(bars: int = 4, fifths: int = 0, mode: str = "major", beats: int = 4, title: str = "Morning Walk") -> str:
    """Crotchets in the right hand over one held note in the left, in any x/4 time."""
    right = "".join(note("CDEFGAB"[i % 7], 4, 1, "quarter", 1, 1) for i in range(beats))
    held = {2: "half", 3: "half", 4: "whole"}[beats]  # the type is cosmetic here; the duration is what counts
    body = right + f"<backup><duration>{beats}</duration></backup>" + note("C", 3, beats, held, 2, 5)
    first = attributes(fifths=fifths, mode=mode, beats=beats, beat_type=4)
    return score([measure(n, body, first if n == 1 else "") for n in range(1, bars + 1)], title=title)
