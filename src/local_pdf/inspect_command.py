"""local-pdf inspect: a map of the document."""

import argparse
import json

import pdf_inspector

from local_pdf.areas import crops, page_sizes
from local_pdf.document import call_inspector, extract_pages, open_pdf
from local_pdf.outline import is_figure, looks_like_math, page_outline, shorten
from local_pdf.output import BODY_BYTES, DATA_NOTICE, UserError, page_ranges

INSPECT_MAX_CHARS = 5_000
LONG_PAGE_CHARS = 8_000  # inspect names the length of a page only above this
CHARS_PER_TOKEN = 4  # rough estimate for English text


def document_map(name: str) -> dict:
    data, detected = open_pdf(name)
    texts = extract_pages(data, list(range(1, detected.page_count + 1)))
    images: dict[int, int] = {}
    for item in call_inspector(pdf_inspector.extract_text_with_positions_bytes, data):
        if item.item_type == "image":
            images[item.page] = images.get(item.page, 0) + 1
    sizes, warning = {}, ""
    try:
        sizes = page_sizes(data).upright
    except UserError as error:
        warning = f"{error}; the places of figures and tables are not known"
    areas = crops(data, texts, sizes)
    need_ocr = sorted(
        set(detected.pages_needing_ocr) - {n for n, page in texts.items() if page.is_plain and not page.needs_ocr}
        | {n for n, page in texts.items() if page.needs_ocr}
    )
    pages = []
    for number, page in texts.items():
        headings, captions = page_outline(page.text)
        flags = [
            name
            for name, is_set in {
                "OCR-NEEDED": number in need_ocr,
                "TEXT-LOSS": page.lost_text,
                "FIGURE": any(map(is_figure, captions)) or number in images,
                "TABLE": page.has_table or any(c.lower().startswith("table") for c in captions),
                "TABLE-CHECK": page.has_table_warning,
                "MATH": looks_like_math(page.text),
            }.items()
            if is_set
        ]
        pages.append(
            {
                "page": number,
                "chars": len(page.text),
                "flags": flags,
                "embedded_images": images.get(number, 0),
                "crop": areas[number] and [round(share, 3) for share in areas[number]],
                "headings": headings,
                "captions": captions,
            }
        )
    total = sum(page["chars"] for page in pages)
    return {
        "notice": DATA_NOTICE,  # first, because JSON has no place for a line before the data
        "title": shorten(detected.title or "", 120),
        "page_count": detected.page_count,
        "pdf_type": detected.pdf_type,
        "confidence": round(detected.confidence, 2),
        "pages_needing_ocr": need_ocr,
        "total_chars": total,
        "estimated_tokens": total // CHARS_PER_TOKEN,
        "warning": warning,
        "pages": pages,
    }


def outline_lines(pages: list[dict], max_headings: int, width: int) -> list[str]:
    lines = []
    for page in pages:
        flags = f" [{', '.join(page['flags'])}]" if page["flags"] else ""
        length = " no text" if not page["chars"] else ""
        if page["chars"] > LONG_PAGE_CHARS:
            length = f" {page['chars']} characters"
        headings = [shorten(heading, width) for heading in page["headings"][:max_headings]]
        more = len(page["headings"]) - len(headings)
        lines.append(
            f"p{page['page']}{length}{flags} {' | '.join(headings)}{f' | +{more} headings' if more else ''}".rstrip()
        )
        lines += [f" - {shorten(caption, width + 30)}" for caption in page["captions"]]
    return lines


def command_inspect(options: argparse.Namespace) -> None:
    info = document_map(options.file)
    if options.json:
        text = json.dumps(info, ensure_ascii=False)
        if len(text.encode()) > BODY_BYTES:
            raise UserError("the JSON map of this document is too long; use inspect without --json")
        print(text)
        return
    print(DATA_NOTICE)
    print(
        f"{info['page_count']} pages, {info['total_chars']} characters, type {info['pdf_type']}, "
        f"pages needing OCR: {page_ranges(info['pages_needing_ocr']) or 'none'}"
    )
    if info["warning"]:
        print(f"[local-pdf: {info['warning']}]")
    print(f"Title: {info['title'] or '-'}")
    for max_headings, width in ((8, 90), (4, 60), (2, 40)):  # long documents get a coarser outline
        lines = outline_lines(info["pages"], max_headings, width)
        if len("\n".join(lines)) <= INSPECT_MAX_CHARS:
            break
    shown, size = [], 0
    for line in lines:
        size += len(line) + 1
        if size > INSPECT_MAX_CHARS:
            shown.append(
                f"[outline cut here: {len(lines) - len(shown)} more lines. Use search to find the page you need.]"
            )
            break
        shown.append(line)
    print("\n".join(shown))
