"""Run: pytest tests"""
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "pocket-tts-streaming"))
from markdown_cleanup import strip, strip_stream  # noqa: E402
from workaround_german_numbers import apply_stream  # noqa: E402

CASES = [
    ("beträgt gerade **8867 Watt** (also 8,9 kW).", "beträgt gerade 8867 Watt (also 8,9 kW)."),
    ("Das ist *wichtig*, __sehr__ _wichtig_ und ***ganz*** ~~falsch~~ richtig.",
     "Das ist wichtig, sehr wichtig und ganz falsch richtig."),
    ("## Status\n- **Licht:** an\n* Heizung aus\n+ Tür zu\n", "Status.\nLicht: an.\nHeizung aus.\nTür zu.\n"),
    ("- [x] Müll\n- [ ] Papier", "Müll.\nPapier"),
    ("- **Licht:**\n- *Bad*\n1. Flur!\nText\nText", "Licht:\nBad.\n1. Flur!\nText\nText"),
    ("> Zitat\nText", "Zitat\nText"),
    ("Der Sensor `sensor.haus_strom` meldet *nichts*.", "Der Sensor sensor.haus_strom meldet nichts."),
    ("Siehe [die Anleitung](https://example.org/a_b) dazu.", "Siehe die Anleitung dazu."),
    ("[happy] Hallo! [alba_2] **Gut**.", "[happy] Hallo! [alba_2] Gut."),
    ("3*4 und 3 * 4 sind 12, -5 °C, 5 - 10 Minuten", "3*4 und 3 * 4 sind 12, -5 °C, 5 - 10 Minuten"),
    ("Ganz normaler Text - ohne alles.", "Ganz normaler Text - ohne alles."),
]


@pytest.mark.parametrize("text, spoken", CASES)
def test_strip(text, spoken):
    assert strip(text) == spoken


@pytest.mark.parametrize("pattern", [r"\S+\s*", r"\s*\S+|\s+$", r"[\s\S]", r"[\s\S]{1,3}", r"[\s\S]{1,7}", r"[\s\S]+"])
@pytest.mark.parametrize("text, spoken", CASES)
def test_stream_gives_the_same_result_as_complete_text(text, spoken, pattern):
    chunks = re.findall(pattern, text)
    assert "".join(strip_stream(chunks)) == spoken


def test_table():
    text = "| Raum | Grad |\n|---|:---:|\n| Bad | 22 |\n"
    for spoken in (strip(text), "".join(strip_stream(re.findall(r"\S+\s*", text)))):
        assert [line for line in spoken.splitlines() if line.strip(" ,")] == ["Raum, Grad.", "Bad, 22."]


def test_stream_does_not_wait_for_the_end():
    assert next(strip_stream(iter(["Guten ", "Morgen ", "[offen"]))) == "Guten"


def test_unfinished_markdown_is_not_lost():
    assert "".join(strip_stream(["Hallo [Link](http", "://x"])).startswith("Hallo")
    assert "".join(strip_stream(["Hallo **Welt"])) == "Hallo Welt"


def test_together_with_the_german_numbers():
    text = "Der gesamte Hausstromverbrauch beträgt gerade **8867 Watt** (also 8,9 kW)."
    assert "".join(apply_stream(strip_stream(re.findall(r"[\s\S]{1,4}", text)), "de")) == (
        "Der gesamte Hausstromverbrauch beträgt gerade achttausendachthundertsiebenundsechzig Watt "
        "(also acht Komma neun Kilowatt).")
