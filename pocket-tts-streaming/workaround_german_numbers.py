"""WORKAROUND: spells out numbers in German text before it reaches Pocket TTS.

The German Pocket TTS model (seen with pocket-tts 4.0.1 and the voice anna) speaks
digits unintelligibly. This is a shortcoming of the model, not a feature of this add-on.

To remove it once Pocket TTS reads German numbers itself:
1. delete this file and tests/test_workaround_german_numbers.py
2. remove the import and the two calls in wyoming_server.py (search for german_numbers), keep markdown_cleanup
3. remove the file name from the COPY line in the Dockerfile

Only apply() and apply_stream() are used from outside. Other languages are left unchanged.
"""
import logging
import re

_LOGGER = logging.getLogger("PocketTTSStreaming.german_numbers")

_ONES = ["null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf",
         "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn"]
_TENS = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]
_MONTHS = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober", "November",
           "Dezember"]
_UNITS = {"%": "Prozent", "€": "Euro", "EUR": "Euro", "$": "Dollar", "°C": "Grad", "°": "Grad", "KB": "Kilobyte",
          "MB": "Megabyte", "GB": "Gigabyte", "TB": "Terabyte", "MiB": "Mebibyte", "GiB": "Gibibyte", "mm": "Millimeter",
          "cm": "Zentimeter", "km": "Kilometer", "kg": "Kilogramm", "kW": "Kilowatt", "kWh": "Kilowattstunden",
          "ms": "Millisekunden", "Min": "Minuten", "min": "Minuten", "Std": "Stunden",
          "h": "Stunden", "s": "Sekunden", "W": "Watt", "Wh": "Wattstunden", "V": "Volt", "A": "Ampere", "m": "Meter",
          "m²": "Quadratmeter", "m³": "Kubikmeter", "l": "Liter", "L": "Liter", "g": "Gramm", "km/h": "Kilometer pro Stunde",
          "m/s": "Meter pro Sekunde", "l/min": "Liter pro Minute", "hPa": "Hektopascal", "mbar": "Millibar", "bar": "Bar",
          "lx": "Lux", "ppm": "ppm", "dB": "Dezibel", "Hz": "Hertz", "°F": "Grad Fahrenheit",
          "µg/m³": "Mikrogramm pro Kubikmeter", "μg/m³": "Mikrogramm pro Kubikmeter", "ct": "Cent"}
_UNIT = "|".join(sorted(map(re.escape, _UNITS), key=len, reverse=True))


def cardinal(n: int) -> str:
    """24 -> vierundzwanzig"""
    if n < 0:
        return "minus " + cardinal(-n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        one = n % 10
        return (("ein" if one == 1 else _ONES[one]) + "und" if one else "") + _TENS[n // 10]
    for size, word in ((100, "hundert"), (1000, "tausend")):
        if n < size * (10 if size == 100 else 1000):
            head, rest = divmod(n, size)
            return _joined(head) + word + (cardinal(rest) if rest else "")
    for size, one, many in ((10**9, "eine Milliarde", "Milliarden"), (10**6, "eine Million", "Millionen")):
        if n >= size:
            head, rest = divmod(n, size)
            return (one if head == 1 else f"{cardinal(head)} {many}") + (" " + cardinal(rest) if rest else "")
    raise ValueError(n)


def _joined(n: int) -> str:
    """Zahl vor "hundert" oder "tausend": einhundert, einhunderteintausend."""
    word = cardinal(n)
    return word[:-1] if word.endswith("eins") else word


def ordinal(n: int, ending: str = "e") -> str:
    """3 -> dritte, mit ending="en" dritten"""
    special = {1: "erst", 3: "dritt", 7: "siebt", 8: "acht"}
    tail = n % 100
    if tail in special:
        head = cardinal(n - tail) if n > tail else ""
        return head + special[tail] + ending
    return cardinal(n) + ("t" if 0 < tail < 20 else "st") + ending


def _digits(text: str) -> str:
    return " ".join(_ONES[int(c)] for c in text)


def _whole(text: str) -> str:
    """Ganze Zahl. Telefonnummern, Kennungen und führende Nullen Ziffer für Ziffer."""
    if len(text) > 9 or len(text) > 1 and text[0] == "0":
        return _digits(text)
    n = int(text)
    if 1900 <= n < 2000:                                     # meist eine Jahreszahl
        return "neunzehnhundert" + (cardinal(n - 1900) if n > 1900 else "")
    return cardinal(n)


def _date(day: str, month: str, year: str = "", ending: str = "e") -> str | None:
    if not (1 <= int(day) <= 31 and 1 <= int(month) <= 12):
        return None
    full = "20" + year if len(year) == 2 else year
    return f"{ordinal(int(day), ending)} {_MONTHS[int(month) - 1]}" + (f" {_whole(full)}" if full else "")


def _ending(before: str) -> str:
    """"der dritte Mai", aber "am dritten Mai"."""
    word = (re.findall(r"\w+", before) or [""])[-1].lower()
    return "e" if word in ("der", "die", "das", "") else "er" if word in ("ein", "kein") else "en"


def _one(after: str) -> str:
    """Die Eins vor einem Hauptwort: "eine Karte", "ein Fehler", sonst "eins"."""
    noun = re.match(r" ([A-ZÄÖÜ][\w-]*)", after)
    if not noun:
        return "eins"
    return "eine" if re.search(r"(e|ung|heit|keit|schaft|ion|tät|ik|ur|datei)$", noun[1]) else "ein"


def spell(text: str) -> str:
    """Ersetzt alle Ziffern durch Wörter."""
    def dated(m):
        return _date(m[1], m[2], m[3] or "", _ending(text[:m.start()])) or m[0]

    def iso(m):
        return _date(m[3], m[2], m[1], _ending(text[:m.start()])) or m[0]

    def clock(m):
        hour, minute = int(m[1]), int(m[2])
        if hour > 24 or minute > 59:
            return m[0]
        return ("ein" if hour == 1 else cardinal(hour)) + " Uhr" + (f" {cardinal(minute)}" if minute else "")

    def nth(m):
        return f"{m[1]} {ordinal(int(m[2]), _ending(m[1]))} "

    text = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})(?!\d)", iso, text)
    text = re.sub(r"(?<![\d.])(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})?(?![\d.])", dated, text)
    text = re.sub(r"(?<![\d:])(\d{1,2}):(\d{2})(?::\d{2})?(?![\d:])(?: Uhr)?", clock, text)
    # Ordnungszahl nur, wenn Artikel oder Monat es zeigen. Sonst beendet der Punkt den Satz.
    text = re.sub(rf"(\w+) (\d{{1,2}})\. (?={'|'.join(_MONTHS)})", nth, text)
    text = re.sub(r"\b((?:[Aa]m|[Ii]m|[Dd]er|[Dd]ie|[Dd]as|[Dd]em|[Dd]en|[Vv]om|[Zz]um|[Zz]ur|[Bb]eim|[Ee]in)) (\d{1,3})\. (?=\w)",
                  nth, text)
    # Home Assistant liefert Messwerte mit Dezimalpunkt: 21.5 °C
    text = re.sub(rf"(?<![\d.,])(\d+)\.(\d+)(?= ?(?:{_UNIT})(?!\w))", r"\1,\2", text)
    text = re.sub(r"#(?=\d)", "Nummer ", text)
    text = re.sub(r"[€$] ?(\d[\d.,]*\d|\d)", lambda m: f"{m[1]} {m[0][0]}", text)
    text = re.sub(r"\b0\d+(?:[ /-]\d+)+\b", lambda m: ", ".join(_digits(p) for p in re.findall(r"\d+", m[0])), text)
    text = re.sub(r"(\d) ?[–-] ?(?=\d+(?![\w]))(?<![^\W\d_]\d.)", r"\1 bis ", text)
    text = re.sub(r"(?<=\d)-(?=\d)", " ", text)               # Modellnamen wie 3.5-2B
    text = re.sub(r"(?<![\d,.])((?:\d{1,3}(?:\.\d{3})+|\d+)),(\d\d) ?(€|EUR)(?!\w)", lambda m:
                  f"{m[1]} Euro" + (f" {cardinal(int(m[2]))}" if int(m[2]) else ""), text)
    text = re.sub(r"(?<=\d) ?/ ?(?=\d)", " von ", text)
    text = re.sub(rf"(?<=\d) ?({_UNIT})(?!\w)", lambda m: " " + _UNITS[m[1]], text)
    text = re.sub(r"(?<![\w)])[-−](?=\d)", "minus ", text)

    def number(m):
        raw, after = m[0], m.string[m.end():]
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", raw):   # Tausenderpunkte: 1.234,5
            raw = raw.replace(".", "")
        if m := re.fullmatch(r"(\d+),(\d+)", raw):
            word = f"{_whole(m[1])} Komma {_digits(m[2])}"
        elif "." in raw or "," in raw:                       # Version, IP-Adresse, Aufzählung
            word = re.sub(r"\d+", lambda p: _whole(p[0]), raw).replace(".", " Punkt ").replace(",", ", ")
        else:
            word = _one(after) if raw == "1" else _whole(raw)
        return word

    text = re.sub(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])", " ", text)   # Qwen3 -> Qwen 3
    text = re.sub(r"\d+(?:[.,]\d+)*", number, text)
    return re.sub(r"\bein(?:s|e)? ((?:Kilowatt|Watt)?[Ss]tunde|Minute|Sekunde)n\b", r"eine \1", text)


# Voice tags such as [alba_2] and links are handled by the server and must stay as they are
_PROTECTED = re.compile(r"(\[[^\]]*\]|\S*(?:://|www\.)\S*)")


def apply(text: str, language_code: str) -> str:
    """Returns the complete text as it should be spoken."""
    if language_code != "de":
        return text
    try:
        return "".join(part if i % 2 else spell(part) for i, part in enumerate(_PROTECTED.split(text)))
    except Exception as e:                                   # must never stop the speech output
        _LOGGER.error(f"Could not spell out the numbers: {e}")
        return text


def apply_stream(chunks, language_code: str):
    """Same for streamed text. Has to run before the sentence splitter, which may separate "21.5" from "°C".

    Text is held back until two words without digits follow each other: the first one completes the number
    before it (unit, month), the second one may belong to a number after it ("am" 3. Januar).
    """
    if language_code != "de":
        yield from chunks
        return
    buffer = ""
    for chunk in chunks:
        buffer += chunk
        words = list(re.finditer(r"\S+\s+", buffer))         # complete words only
        for word, following in reversed(list(zip(words, words[1:]))):
            if not re.search(r"\d", word[0] + following[0]):
                yield apply(buffer[:word.end()], language_code)
                buffer = buffer[word.end():]
                break
    if buffer:
        yield apply(buffer, language_code)
