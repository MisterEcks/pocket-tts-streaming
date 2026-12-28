"""Removes Markdown before the text is spoken.

Language models like to answer in Markdown, and Home Assistant passes it on unchanged.
Pocket TTS then tries to speak characters such as ** and produces made-up words.
This applies to every language. Voice tags such as [happy] stay as they are.

Only strip() and strip_stream() are used from outside.
"""
import logging
import re

_LOGGER = logging.getLogger("PocketTTSStreaming.markdown")

# Longest text held back while waiting for the end of a link
_MAX_LINK = 500
_OPEN_LINK = re.compile(r"!?\[[^\]\n]*(?:\](?:\([^)\n]*)?)?$")


def _end_line(match) -> str:
    """Headings, list items and table rows rarely end with a punctuation mark. Without one there is no pause."""
    content = match[1].rstrip(" \t|")
    words = content.rstrip("*_~`")
    return content + "." * bool(re.search(r"\w", words) and words[-1] not in ".!?:;,…") + "\n"


def _strip(text: str) -> str:
    text = re.sub(r"^([ \t]*(?:(?:#{1,6}|[-*+•]|\d+[.)])[ \t]|\|).*)\n", _end_line, text, flags=re.M)
    text = re.sub(r"!?\[([^\]\n]*)\]\([^)\n]*\)", r"\1", text)           # links and images: only the text
    text = re.sub(r"```\w*|~~~\w*|`", "", text)                          # code
    text = re.sub(r"^[ \t]*(?:>[ \t]*)+", "", text, flags=re.M)          # quotes
    text = re.sub(r"^[ \t]*(?:#{1,6}|[-*+•])[ \t]+(?:\[[ xX]\][ \t]+)?", "", text, flags=re.M)  # headings, lists
    text = re.sub(r"(?<![^\s|]):?(?:-{3,}|\*{3,}|_{3,}):?(?![^\s|])", "", text)  # rules, table separators
    text = re.sub(r"^[ \t]*\|[ \t|]*|[ \t]*\|[ \t]*$", "", text, flags=re.M)     # outer table borders
    text = re.sub(r"[ \t]*\|[ \t|]*", ", ", text)                        # inner ones become a pause
    text = re.sub(r"~~", "", text)
    text = re.sub(r"(?<!\d)\*+(?=\S)|(?<=\S)\*+(?!\d)", "", text)        # emphasis, but not 3*4 or 3 * 4
    return re.sub(r"(?<![\w\[])_+(?=\w)|(?<=\w)_+(?![\w\]])", "", text)  # but not in sensor_name


def strip(text: str) -> str:
    """Returns the complete text without Markdown."""
    try:
        return _strip(text)
    except Exception as e:                                               # must never stop the speech output
        _LOGGER.error(f"Could not remove the Markdown: {e}")
        return text


def strip_stream(chunks):
    """Same for streamed text. The current line is cleaned again with every new word, as the meaning of a
    character depends on what precedes it, and only the new part is passed on."""
    line, sent = "", 0
    for chunk in chunks:
        line += chunk
        while "\n" in line:
            complete, line = line.split("\n", 1)
            yield strip(complete + "\n")[sent:]
            sent = 0
        words = re.match(r"(?:\S*\s+)*", line)[0]                        # without the unfinished last word
        link = _OPEN_LINK.search(words)
        if link and len(words) - link.start() < _MAX_LINK:                # wait until the link is complete
            words = words[:link.start()]
        ready = strip(words).rstrip()
        if len(ready) > sent:
            yield ready[sent:]
            sent = len(ready)
    if line:
        yield strip(line)[sent:]
