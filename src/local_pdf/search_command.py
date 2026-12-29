"""local-pdf search: find text in the whole document."""

import argparse
import re
import signal

from local_pdf.document import Page, extract_pages, note_lines, open_pdf
from local_pdf.outline import HEADING, shorten
from local_pdf.output import BODY_BYTES, BODY_LINES, DATA_NOTICE, UserError, brief, cut_to_fit, fits, page_ranges
from local_pdf.tables import MARKDOWN_TABLE

SNIPPET_UNIT_CHARS = 200  # long paragraphs are cut into pieces of about this size for search context
MAX_TABLE_SNIPPET = 3_000
MAX_QUERIES = 10
MANY_MATCHES = 6  # above this number, search shows no extra context unless --context is given
SEARCH_SECONDS = 5


def snippet_units(text: str) -> list[tuple[int, int]]:
    """Cut a page into (start, end) pieces: its lines, long ones divided after about SNIPPET_UNIT_CHARS characters."""
    return [
        match.span()
        for line in re.finditer(r"[^\n]+", text)
        for match in re.compile(rf".{{1,{SNIPPET_UNIT_CHARS}}}(?:\s+|$)|\S+").finditer(text, *line.span())
    ]


def snippet_span(text: str, units: list[tuple[int, int]], start: int, end: int, context: int) -> tuple[int, int]:
    first = next((i for i, unit in enumerate(units) if unit[1] > start), 0)
    last = next((i for i, unit in enumerate(units) if unit[1] >= end), len(units) - 1)
    low, high = units[max(0, first - context)][0], units[min(len(units) - 1, last + context)][1]
    if text.startswith(
        "|", text.rfind("\n", 0, start) + 1
    ):  # inside a table: show it whole, because a row means nothing without its header
        table = next(m for m in MARKDOWN_TABLE.finditer(text) if m.end() >= start)
        if table.end() - table.start() <= MAX_TABLE_SNIPPET:
            low, high = min(low, table.start()), max(high, table.end())
    return low, high


def section_names(pages: dict[int, Page]) -> dict[int, list[tuple[int, str]]]:
    """{page: [(position, heading)]}, where position -1 is the heading that goes on from the page before."""
    names, current = {}, ""
    for number, page in pages.items():
        current = "" if page.is_plain or page.lost_text else current  # headings may be missing there
        names[number] = [(-1, current), *((m.start(), shorten(m[1], 80)) for m in HEADING.finditer(page.text))]
        current = names[number][-1][1]
    return names


def stop_search(*_):
    raise UserError(f"the search took longer than {SEARCH_SECONDS} seconds; use a simpler pattern")


def compile_query(query: str, regex: bool) -> re.Pattern:
    if not query.strip():
        raise UserError("the query is empty")
    try:
        return re.compile(query if regex else r"\s+".join(map(re.escape, query.split())), re.IGNORECASE)
    except (re.error, OverflowError, RecursionError) as error:
        raise UserError(f"bad regular expression: {brief(str(error))}") from None


def find_matches(pages: dict[int, Page], patterns: list[re.Pattern]) -> list[list[tuple[int, int, int]]]:
    """[(page, start, end), ...] for every pattern, within SEARCH_SECONDS altogether."""
    signal.signal(signal.SIGALRM, stop_search)
    signal.setitimer(signal.ITIMER_REAL, SEARCH_SECONDS)
    found = [
        [
            (number, *match.span())
            for number, page in pages.items()
            for match in pattern.finditer(page.text)
            if match.group()
        ]
        for pattern in patterns
    ]
    signal.setitimer(signal.ITIMER_REAL, 0)
    return found


def summary_line(query: str, found: list[tuple[int, int, int]], max_matches: int, is_short: bool) -> str:
    if not found:
        return f"'{brief(query, 60)}': 0 matches. Try another word, a shorter part of it, or --regex"
    pages = page_ranges(sorted({number for number, *_ in found}))
    shown = f"; the first {max_matches} are shown" if len(found) > max_matches else ""
    short = ", short snippets only: a more exact query shows more" if is_short else ""
    return f"'{brief(query, 60)}': {len(found)} matches on pages {pages}{shown}{short}"


def command_search(options: argparse.Namespace) -> None:
    if len(options.query) > MAX_QUERIES:
        raise UserError(f"at most {MAX_QUERIES} queries in one search")
    patterns = [compile_query(query, options.regex) for query in options.query]
    data, detected = open_pdf(options.file)
    pages = extract_pages(data, list(range(1, detected.page_count + 1)))
    results = find_matches(pages, patterns)

    snippets: list[list[int]] = []  # [page, start, end, first match]; overlapping ones on a page are joined
    units: dict[int, list] = {}
    for query, found in zip(options.query, results):
        is_short = options.context is None and len(found) > MANY_MATCHES
        context = 0 if is_short else 2 if options.context is None else options.context
        print(summary_line(query, found, options.max_matches, is_short))
        for number, start, end in found[: options.max_matches]:
            text = pages[number].text
            low, high = snippet_span(text, units.setdefault(number, snippet_units(text)), start, end, context)
            if known := next((s for s in snippets if s[0] == number and low <= s[2] and s[1] <= high), None):
                known[1:3] = min(low, known[1]), max(high, known[2])
            else:
                snippets.append([number, low, high, start])
    for label, numbers in (
        ("without text, not searched", [n for n, page in pages.items() if not page.text]),
        ("with missing text, use render", [n for n, page in pages.items() if page.lost_text and page.text]),
    ):
        if numbers:
            print(f"Pages {label}: {page_ranges(numbers)}")
    if not snippets:
        return
    sections, body, warned = section_names(pages), "", set()
    for index, (number, low, high, start) in enumerate(snippets, 1):
        name = [heading for position, heading in sections[number] if position <= start][-1]
        notes = "" if number in warned else note_lines(number, pages[number])
        head = f"--- Page {number}{f', section: {name}' if name else ''}\n{notes}"
        section = f"{head}{pages[number].text[low:high].strip()}\n"
        if not fits((body + section).rstrip("\n"), options.max_chars):
            if not body:
                text = section[len(head) :].rstrip("\n")
                shown = cut_to_fit(text, BODY_BYTES - len(head.encode()), BODY_LINES, options.max_chars)
                body = f"{head}{shown}\n"
                if shown == text and index == len(snippets):  # only the head is above the limit, nothing is missing
                    break
            body += f"[output limit of {options.max_chars} characters reached; use a more exact query]\n"
            break
        body += section
        warned.add(number)
    print(f"{DATA_NOTICE}\n{body}", end="")
