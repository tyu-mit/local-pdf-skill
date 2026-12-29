"""Make text of a document safe to print: nothing invisible, and nothing that reads like a line of this program."""

import re
import unicodedata

# Control characters, and the format characters that hide text or change its direction
INVISIBLE = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u061c\u180e\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff\ufff9-\ufffb"
    "\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e007f]"
)
LINE_SEPARATORS = re.compile("[\u2028\u2029]")
DASHES = (
    "-\u058a\u05be\u1400\u1806\u2010-\u2015\u2212\u2e17\u2e1a\u2e3a\u2e3b\u2e40\u2e5d"
    "\u301c\u3030\u30a0\ufe31\ufe32\ufe58\ufe63\uff0d\U00010ead"
)
# Blank-looking characters and Markdown emphasis, which a reader or a later step skips
SKIPPED = r"\s*_`~\\\u034f\u115f\u1160\u2800\u3164\uffa0"
# Every character that can begin a marker: [ and <, also in their wide forms, and a dash with another one behind it
OPENING = re.compile(rf"[\[\ufe47\uff3b<\u226e\ufe64\uff1c]|[{DASHES}](?=[^a-zA-Z\d|]*?[{DASHES}])")
MARKER = re.compile(
    r"\[(?:local-pdf:|textfromthepdf|returnedpages|page\d+wascut|outlinecut|outputlimit)|<!-+page|-{3,}page\d"
)
IS_SKIPPED, IS_DASH = re.compile(f"[{SKIPPED}]"), re.compile(f"[{DASHES}]")
MARKER_CHARACTER = re.compile(r"[a-z\d\[<!:\-]")
LONGEST_MARKER = 24


def without_invisible(text: str) -> str:
    return INVISIBLE.sub("", LINE_SEPARATORS.sub("\n", text))


def plain_beginning(text: str, start: int) -> str:
    """The first characters from here in their simplest form: small letters without spaces, accents and emphasis."""
    plain = ""
    for index in range(start, len(text)):
        if IS_SKIPPED.match(text[index]):
            continue
        for character in unicodedata.normalize("NFKD", text[index]).casefold():
            if unicodedata.category(character).startswith("M"):
                continue
            simple = "-" if IS_DASH.match(character) else character
            if not MARKER_CHARACTER.match(simple):
                return plain
            plain += simple
        if len(plain) >= LONGEST_MARKER:
            break
    return plain


def without_markers(text: str) -> str:
    """Replace the first character of everything that reads like a marker. The length stays the same, for --offset."""

    def replace(opening: re.Match) -> str:
        if not MARKER.match(plain_beginning(text, opening.start())):
            return opening[0]
        return "~" if IS_DASH.match(opening[0]) else "("

    return OPENING.sub(replace, text)
