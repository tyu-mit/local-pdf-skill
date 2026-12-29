"""Headings, captions and formulas in the text of a page."""

import re

from local_pdf.untrusted import without_invisible, without_markers

HEADING = re.compile(r"^#+ +(.*\S)", re.MULTILINE)
CAPTION = re.compile(r"^[\s>*_#]*((?:Figure|Fig\.|Table|Scheme|Algorithm)\s*[A-Z]?\d+[.:].*)", re.IGNORECASE)
MATH_SYMBOLS = re.compile(r"[\u0370-\u03ff\u2200-\u22ff·×±²³]")  # Greek letters, operators, root, sum


def shorten(text: str, width: int) -> str:
    """A title, heading or caption of the document for one line of output."""
    text = " ".join(without_invisible(text).replace("*", "").split())
    return without_markers(text if len(text) <= width else text[: width - 1].rstrip() + "…")


def page_outline(text: str) -> tuple[list[str], list[str]]:
    """Headings and Figure/Table captions of one page."""
    headings, captions = [], []
    lines = [line for line in text.splitlines() if line.strip()]
    for line, following in zip(lines, [*lines[1:], ""]):
        if caption := CAPTION.match(line):  # a caption without a full stop goes on in the next line
            captions.append(
                shorten(caption[1] if caption[1].rstrip().endswith(".") else f"{caption[1]} {following}", 160)
            )
        elif line.startswith("#"):
            headings.append(shorten(line.lstrip("# "), 100))
    return headings, captions


def looks_like_math(text: str) -> bool:
    return any(len(MATH_SYMBOLS.findall(line)) >= 4 and len(line) < 400 for line in text.splitlines())


def is_figure(caption: str) -> bool:
    return bool(re.match(r"(figure|fig\.|scheme)", caption, re.IGNORECASE))
