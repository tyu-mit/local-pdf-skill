"""Open a PDF and extract the text of its pages."""

import re
import stat
from dataclasses import dataclass, field
from pathlib import Path

import pdf_inspector
from pdf_inspector import PdfResult

from local_pdf.limits import MAX_DOCUMENT_PAGES, MAX_FILE_MB, limit
from local_pdf.output import UserError, brief
from local_pdf.poppler import TEXT_SECONDS, run_poppler
from local_pdf.tables import MERGED_NOTE, REPAIRED_NOTE, fix_merged_cells
from local_pdf.untrusted import without_invisible, without_markers

KEPT_TEXT_SHARE = 0.7
OCR_NOTE = "text may be incomplete or wrong; use render to check"
FALLBACK_NOTE = "plain text from pdftotext, because pdf-inspector lost part of the page"
LOST_NOTE = "part of the text is missing here and pdftotext did not help ({}); use render to see the page"


@dataclass
class Page:
    """One page.

    `text` is what --offset counts: the compacted Markdown with repaired tables, or the compacted pdftotext text.
    Warnings are kept apart in `notes`.
    """

    text: str
    notes: list[str] = field(default_factory=list)
    needs_ocr: bool = False
    lost_text: bool = False
    has_table: bool = False
    is_plain: bool = False  # from pdftotext, so it has no headings or Markdown tables
    # The cells with letters of every table that needs a check, to find the table on the page
    doubtful_tables: list[set[str]] = field(default_factory=list)

    @property
    def has_table_warning(self) -> bool:
        return MERGED_NOTE in self.notes or REPAIRED_NOTE in self.notes


def note_lines(number: int, page: Page) -> str:
    return "".join(f"[local-pdf: page {number}: {note}]\n" for note in page.notes)


def read_pdf(name: str) -> bytes:
    path, max_megabytes = Path(name), limit(MAX_FILE_MB)
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise UserError(f"not a regular file: {brief(name)}")
        with path.open("rb") as file:
            data = file.read(max_megabytes * 1_000_000 + 1)
    except FileNotFoundError:
        raise UserError(f"file not found: {brief(name)}") from None
    except OSError as error:
        raise UserError(f"cannot open {brief(name)}: {error.strerror}") from None
    if len(data) > max_megabytes * 1_000_000:
        raise UserError(f"the file is larger than {max_megabytes} MB; set {MAX_FILE_MB} to a higher number to allow it")
    return data


def call_inspector(function, *args):
    """Call pdf_inspector and turn its errors, including Rust panics (a BaseException), into a UserError."""
    try:
        return function(*args)
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as error:
        message = str(error)
        if "encrypted" in message.lower():
            message = "the PDF is encrypted and needs a password; use an unlocked copy"
        raise UserError(f"cannot read this PDF: {brief(message, 300)}") from None


def open_pdf(name: str) -> tuple[bytes, PdfResult]:
    """The content of the file, and what a quick look at it says: page count, type, title."""
    data, max_pages = read_pdf(name), limit(MAX_DOCUMENT_PAGES)
    detected = call_inspector(pdf_inspector.detect_pdf_bytes, data)
    if detected.page_count > max_pages:
        raise UserError(
            f"the document has {detected.page_count} pages, the limit is {max_pages}; "
            f"set {MAX_DOCUMENT_PAGES} to a higher number to allow it"
        )
    return data, detected


def parse_pages(spec: str, page_count: int) -> list[int]:
    """'1-3,8' -> [1, 2, 3, 8]. Page numbers start at 1."""
    pages: set[int] = set()
    for part in spec.split(","):
        match = re.fullmatch(r"\s*(\d{1,6})(?:\s*-\s*(\d{1,6}))?\s*", part, re.ASCII)
        if not match:
            raise UserError(f"bad page spec '{brief(spec, 60)}': use numbers and ranges such as 1-3,8")
        first, last = int(match[1]), int(match[2] or match[1])
        if first > last:
            raise UserError(f"bad page range {part.strip()!r}: the first page is after the last")
        if first < 1 or last > page_count:
            raise UserError(f"page {part.strip()} is outside this document (pages 1-{page_count})")
        pages.update(range(first, last + 1))
    return sorted(pages)


def compact(markdown: str) -> str:
    """Shorten padding that costs tokens and carries nothing, and make the text safe to print."""
    text = without_invisible(markdown)
    text = re.sub(r"(?:\.[ \t]?){5,}", " ... ", text)  # dot leaders
    text = re.sub(r"(?<=\S)[ \t]{2,}", " ", text)  # padding inside lines, also in tables
    text = re.sub(r"\|[ \t]*:?-{3,}:?[ \t]*(?=\|)", "|---", text)
    text = re.sub(r"[ \t]+$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return without_markers(text)  # last, because the steps before can bring the parts of a marker together


def plain_text(data: bytes, page: int) -> str:
    """One page through pdftotext, from standard input to standard output, so nothing is written to disk."""
    arguments = ["-layout", "-f", str(page), "-l", str(page), "-", "-"]
    return compact(run_poppler("pdftotext", arguments, TEXT_SECONDS, input=data).decode(errors="replace"))


def letters(text: str) -> int:
    return sum(map(str.isalnum, text))


def recover_lost_text(data: bytes, number: int, page: Page, has_image: bool) -> Page:
    """Ask pdftotext for the text that pdf_inspector dropped.

    pdf_inspector takes lines that begin with "Page 3" for running headers, in the worst case the whole page.
    """
    try:
        fallback, reason = plain_text(data, number), "it found no more text"
    except UserError as error:
        fallback, reason = "", str(error)
    if letters(fallback) > letters(page.text):
        needs_ocr = page.needs_ocr and has_image  # pdf_inspector asks for OCR on every page without a result
        return Page(fallback, [FALLBACK_NOTE], needs_ocr, has_table=page.has_table, is_plain=True)
    return Page(page.text, [LOST_NOTE.format(reason)], page.needs_ocr, lost_text=True, has_table=page.has_table)


def extract_pages(data: bytes, numbers: list[int]) -> dict[int, Page]:
    from_zero = [number - 1 for number in numbers]  # only this function of pdf_inspector counts pages from 0
    result = call_inspector(pdf_inspector.extract_pages_markdown_bytes, data, from_zero)
    present, with_images = dict.fromkeys(numbers, 0), set()
    for item in call_inspector(pdf_inspector.extract_text_with_positions_bytes, data, numbers):
        if item.item_type == "image":
            with_images.add(item.page)
        else:
            present[item.page] += letters(item.text)
    pages, with_tables = {}, set(result.pages_with_tables)
    for extracted in result.pages:
        number = extracted.page + 1
        page = Page(
            compact(extracted.markdown),
            needs_ocr=extracted.needs_ocr or number in result.pages_needing_ocr,
            has_table=number in with_tables,
        )
        if letters(page.text) < KEPT_TEXT_SHARE * present[number]:  # measured before anything is added or repaired
            page = recover_lost_text(data, number, page, number in with_images)
        page.text, notes, page.doubtful_tables = fix_merged_cells(page.text)
        page.notes += notes + ([OCR_NOTE] if page.needs_ocr and page.text else [])
        pages[number] = page
    return pages
