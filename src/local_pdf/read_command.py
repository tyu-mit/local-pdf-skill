"""local-pdf read: the text of some pages."""

import argparse

from local_pdf.document import Page, extract_pages, note_lines, open_pdf, parse_pages
from local_pdf.outline import page_outline
from local_pdf.output import BODY_BYTES, BODY_LINES, DATA_NOTICE, UserError, cut_to_fit, fits, page_ranges
from local_pdf.tables import MARKDOWN_TABLE
from local_pdf.untrusted import without_markers


def tables_only(page: Page) -> str:
    """The Markdown tables and table captions of a page, in their order."""
    blocks = [(m.start(), m[0].strip()) for m in MARKDOWN_TABLE.finditer(page.text)]
    if not blocks:
        return ""
    captions = [
        (page.text.find(caption[:20]), caption)
        for caption in page_outline(page.text)[1]
        if caption.lower().startswith("table")
    ]
    return without_markers("\n".join(text for _, text in sorted(blocks + captions)))


def section_of(number: int, page: Page, options: argparse.Namespace) -> tuple[str, str]:
    """Returns (warnings and page anchor, text to print) for one page."""
    text = tables_only(page) if options.tables else page.text[options.offset :]
    notes = note_lines(number, page)
    if not text:
        reason = (
            "no table found in the text of this page; read it without --tables or use render"
            if options.tables
            else "no text left at this offset"
            if options.offset
            else "no text on this page; use render to see it"
        )
        notes += f"[local-pdf: page {number}: {reason}]\n"
    return f"{notes}<!-- Page {number} -->\n", text


def command_read(options: argparse.Namespace) -> None:
    data, detected = open_pdf(options.file)
    numbers = parse_pages(options.pages, detected.page_count)
    if options.offset and (len(numbers) != 1 or options.tables):
        raise UserError("--offset works with exactly one page and without --tables")
    pages = extract_pages(data, numbers)
    body, returned, note = "", [], ""
    for number in numbers:
        head, text = section_of(number, pages[number], options)
        if fits(f"{body}{head}{text}".rstrip("\n"), options.max_chars + len(head)):
            body += f"{head}{text}\n"
            returned.append(number)
            continue
        if not returned:
            # This page is longer than the limit. Its continuation is read alone, so it is extracted alone here too.
            head, text = section_of(number, extract_pages(data, [number])[number], options)
            shown = cut_to_fit(text, BODY_BYTES - len(head.encode()), BODY_LINES - head.count("\n"), options.max_chars)
            body, returned = f"{head}{shown}\n", [number]
            if not text[len(shown) :].strip():  # read alone, the page can be shorter than among others
                break
            how = (
                "read this page without --tables"
                if options.tables
                else f"--pages {number} --offset {options.offset + len(shown)}"
            )
            note = f"Page {number} was cut at the limit. Continue: {how}. "
        break
    remaining = numbers[len(returned) :]
    print(DATA_NOTICE)
    print(body, end="")
    missing = f" NOT returned (limit reached): {page_ranges(remaining)}." if remaining else ""
    print(f"[{note}Returned pages: {page_ranges(returned)}.{missing}]")
