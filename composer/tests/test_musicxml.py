import pytest

from composer.musicxml import InvalidScore, extract_musicxml, validate_musicxml
from scores import attributes, four_four_bar, grade_one_score, measure, note, score


def test_valid_grade_one_score():
    info = validate_musicxml(grade_one_score(), grade=1)
    assert info.model_dump() == {
        "title": "Morning Walk",
        "key_fifths": 0,
        "key_mode": "major",
        "time_signature": "4/4",
        "bars": 4,
    }


def test_extract_strips_fences_and_prose():
    xml = grade_one_score()
    assert extract_musicxml(f"Here it is:\n```xml\n{xml}```\nEnjoy!") == xml.strip()


def test_extract_without_a_score():
    with pytest.raises(InvalidScore, match="complete MusicXML"):
        extract_musicxml("Sorry, I can't do that.")


def test_malformed_xml():
    with pytest.raises(InvalidScore, match="not well-formed"):
        validate_musicxml("<score-partwise><part>", grade=1)


def test_too_many_bars_for_grade_one():
    with pytest.raises(InvalidScore, match="Grade 1 needs 4 bars; the score has 6"):
        validate_musicxml(grade_one_score(bars=6), grade=1)


def test_short_voice_is_reported_with_its_bar():
    short = "".join(note(step, 4, 1, "quarter", 1, 1) for step in "CDE")
    short += "<backup><duration>3</duration></backup>" + note("C", 3, 4, "whole", 2, 5)
    bars = [measure(1, four_four_bar(), attributes())] + [measure(2, short)] + [measure(n, four_four_bar()) for n in (3, 4)]
    with pytest.raises(InvalidScore, match="Bar 2: a voice lasts 3 divisions") as err:
        validate_musicxml(score(bars), grade=1)
    # The left hand fills the bar, so only the right hand is reported.
    assert str(err.value).count("Bar 2") == 1


def test_chords_and_grace_notes_take_no_time():
    body = (
        note("C", 4, 4, "whole", 1, 1)
        + note("E", 4, 4, "whole", 1, 1, chord=True)
        + "<note><grace/><pitch><step>B</step><octave>3</octave></pitch><voice>5</voice><type>eighth</type><staff>2</staff></note>"
        + "<backup><duration>4</duration></backup>"
        + note("C", 3, 4, "whole", 2, 5)
    )
    bars = [measure(1, body, attributes())] + [measure(n, four_four_bar()) for n in (2, 3, 4)]
    assert validate_musicxml(score(bars), grade=1).bars == 4


def test_pickup_bar_is_allowed():
    pickup = note("G", 4, 1, "quarter", 1, 1) + "<backup><duration>1</duration></backup>"
    pickup += "<note><rest/><duration>1</duration><voice>5</voice><type>quarter</type><staff>2</staff></note>"
    bars = [measure(0, pickup, attributes(), implicit=True)] + [measure(n, four_four_bar()) for n in (1, 2, 3)]
    assert validate_musicxml(score(bars), grade=1).bars == 4


def test_key_must_suit_the_grade():
    with pytest.raises(InvalidScore, match="Grade 1 pieces must be in one of these keys"):
        validate_musicxml(grade_one_score(fifths=4), grade=1)
    assert validate_musicxml(grade_one_score(bars=8, fifths=4), grade=5).key_fifths == 4


def test_time_signature_must_suit_the_grade():
    bar = note("C", 4, 3, "half", 1, 1) + "<backup><duration>3</duration></backup>" + note("C", 3, 3, "half", 2, 5)
    bars = [measure(1, bar, attributes(beats=6, beat_type=8))] + [measure(n, bar) for n in (2, 3, 4)]
    with pytest.raises(InvalidScore, match="Time signature 6/8 is not used at grade 1"):
        validate_musicxml(score(bars), grade=1)


def test_six_eight_starts_at_grade_four():
    bar = note("C", 4, 3, "half", 1, 1) + "<backup><duration>3</duration></backup>" + note("C", 3, 3, "half", 2, 5)
    bars = [measure(1, bar, attributes(beats=6, beat_type=8))] + [measure(n, bar) for n in range(2, 9)]
    with pytest.raises(InvalidScore, match="Time signature 6/8 is not used at grade 3"):
        validate_musicxml(score(bars), grade=3)
    assert validate_musicxml(score(bars), grade=4).time_signature == "6/8"
    # A piece started under the old tables, where 6/8 came in at grade 3, still passes on replay.
    assert validate_musicxml(score(bars), grade=3, legacy_grade_table=True).time_signature == "6/8"


def test_keys_moved_by_the_new_table_still_pass_for_legacy_pieces():
    # A major (3 sharps) is grade 3 now, grade 2 before.
    with pytest.raises(InvalidScore, match="Grade 2 pieces must be in one of these keys"):
        validate_musicxml(grade_one_score(bars=6, fifths=3), grade=2)
    assert validate_musicxml(grade_one_score(bars=6, fifths=3), grade=2, legacy_grade_table=True).key_fifths == 3
    assert validate_musicxml(grade_one_score(bars=8, fifths=3), grade=3).key_fifths == 3


def test_piano_needs_two_staves():
    right = "".join(note(step, 4, 1, "quarter", 1, 1) for step in "CDEF")
    bars = [measure(1, right, attributes(staves=1))] + [measure(n, right) for n in (2, 3, 4)]
    with pytest.raises(InvalidScore, match="two staves"):
        validate_musicxml(score(bars), grade=1)


def test_missing_title_and_attributes():
    with pytest.raises(InvalidScore, match="Bar 1 must set divisions, key, time, staves"):
        validate_musicxml(score([measure(n, four_four_bar()) for n in range(1, 5)]), grade=1)
    with pytest.raises(InvalidScore, match="work-title"):
        validate_musicxml(grade_one_score().replace("Morning Walk", ""), grade=1)
