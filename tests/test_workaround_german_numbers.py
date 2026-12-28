"""Tests of the workaround, delete them together with it. Run: pytest tests"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "pocket-tts-streaming"))
from workaround_german_numbers import apply, apply_stream, cardinal, ordinal  # noqa: E402


@pytest.mark.parametrize("n, word", [
    (0, "null"), (1, "eins"), (16, "sechzehn"), (21, "einundzwanzig"), (30, "dreißig"), (101, "einhunderteins"),
    (21000, "einundzwanzigtausend"), (101000, "einhunderteintausend"), (2000001, "zwei Millionen eins")])
def test_cardinal(n, word):
    assert cardinal(n) == word


@pytest.mark.parametrize("n, word", [
    (1, "erste"), (3, "dritte"), (7, "siebte"), (12, "zwölfte"), (20, "zwanzigste"), (103, "einhundertdritte")])
def test_ordinal(n, word):
    assert ordinal(n) == word


@pytest.mark.parametrize("text, spoken", [
    ("Am 3. Januar scheint die Sonne.", "Am dritten Januar scheint die Sonne."),
    ("am 24.12.2026", "am vierundzwanzigsten Dezember zweitausendsechsundzwanzig"),
    ("Es ist 14:30 Uhr.", "Es ist vierzehn Uhr dreißig."),
    ("Es sind 24. Danach mehr.", "Es sind vierundzwanzig. Danach mehr."),
    ("Im Bad sind es 21.5 °C.", "Im Bad sind es einundzwanzig Komma fünf Grad."),
    ("Im Bad sind es 21,5°C.", "Im Bad sind es einundzwanzig Komma fünf Grad."),
    ("Draußen -4 °C bei 1013 hPa", "Draußen minus vier Grad bei eintausenddreizehn Hektopascal"),
    ("Luftfeuchte 45%, Wind 12 km/h", "Luftfeuchte fünfundvierzig Prozent, Wind zwölf Kilometer pro Stunde"),
    ("1.234,5 kWh für 3,50 €", "eintausendzweihundertvierunddreißig Komma fünf Kilowattstunden für drei Euro fünfzig"),
    ("Timer: 1 h, 1 min, 21 min", "Timer: eine Stunde, eine Minute, einundzwanzig Minuten"),
    ("1 Lampe und 2 Rollos", "eine Lampe und zwei Rollos"),
    ("5-10 Minuten", "fünf bis zehn Minuten"),
    ("Version 2026.12.1", "Version zweitausendsechsundzwanzig Punkt zwölf Punkt eins"),
    ("0664 123", "null sechs sechs vier, eins zwei drei"),
    ("Keine Zahl, kein Problem.", "Keine Zahl, kein Problem.")])
def test_apply(text, spoken):
    assert apply(text, "de") == spoken


def test_no_digit_reaches_the_voice():
    text = "v1.2.3, 12.5.26, 99:99, 45.13.2026, 1.000,5 m, 007, 3x, 10:15:30, 1/2, 2026-13-45, 230 V, 3.2 A"
    assert not re.search(r"\d", apply(text, "de"))


@pytest.mark.parametrize("pattern", [r"\S+\s*", r"[\s\S]", r"[\s\S]{1,7}", r"[\s\S]+"])
@pytest.mark.parametrize("text", [
    "Im Wohnzimmer sind es im Moment 21.5 °C und alles ist gut.",
    "Der nächste Termin im Kalender ist am 3. Januar 2027 um 8:15 Uhr.",
    "Die Waschmaschine ist fertig in ungefähr 5 - 10 Minuten.",
    "[alba_2] Hallo! Die Nummer ist 0664 123 456, bitte merken.",
    "Kein Problem."])
def test_stream_gives_the_same_result_as_complete_text(text, pattern):
    assert "".join(apply_stream(re.findall(pattern, text), "de")) == apply(text, "de")


def test_stream_does_not_wait_for_the_end():
    assert next(apply_stream(iter(["Guten ", "Morgen ", "zusammen, ", "es ist 8"]), "de")) == "Guten "


def test_tags_and_links_are_unchanged():
    text = "[alba_2] Siehe http://192.168.1.2:8123/x1 dort."
    assert apply(text, "de") == text


def test_other_languages_are_unchanged():
    assert apply("At 14:30 it was 21.5 °C.", "en") == "At 14:30 it was 21.5 °C."
    assert list(apply_stream(["At 14:", "30"], "en")) == ["At 14:", "30"]
