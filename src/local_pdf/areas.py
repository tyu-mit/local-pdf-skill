"""Find the area of a page that holds its figures and doubtful tables."""

import re
from typing import NamedTuple

import pdf_inspector

from local_pdf.document import Page, call_inspector
from local_pdf.outline import is_figure, looks_like_math, page_outline
from local_pdf.poppler import TEXT_SECONDS, run_poppler

Box = tuple[float, float, float, float]  # left, top, right, bottom as shares of the page
PARTS: dict[str, Box] = {  # a part is 55 % of the width or height, so that halves overlap in the middle
    "left": (0, 0, 0.55, 1),
    "right": (0.45, 0, 1, 1),
    "top": (0, 0, 1, 0.55),
    "bottom": (0, 0.45, 1, 1),
    "top-left": (0, 0, 0.55, 0.55),
    "top-right": (0.45, 0, 1, 0.55),
    "bottom-left": (0, 0.45, 0.55, 1),
    "bottom-right": (0.45, 0.45, 1, 1),
}
CROP_MARGIN = 0.03  # around the area that --part auto finds
# The resolution of a small area is raised up to this size. It is about as many pixels as a quarter page at 150 dpi.
CROP_PIXELS = 650_000
MAX_DPI, DEFAULT_DPI = 300, 150
MIN_FIGURE_SHARE = 0.03  # smaller pictures (logos) do not decide which area of a page is shown


class PageSizes(NamedTuple):
    """{page: (width, height) in points}"""

    every: dict[int, tuple[float, float]]
    # Only pages without rotation whose visible area starts at 0,0, so that text positions fit the picture
    upright: dict[int, tuple[float, float]]


def page_sizes(data: bytes) -> PageSizes:
    arguments = ["-box", "-f", "1", "-l", "999999", "-"]
    output = run_poppler("pdfinfo", arguments, TEXT_SECONDS, input=data).decode(errors="replace")
    angles = re.findall(r"^Page\s+(\d+) rot:\s+(\d+)", output, re.MULTILINE)
    rotated = {int(page) for page, angle in angles if int(angle)}
    boxes: dict[str, dict[int, tuple[float, ...]]] = {"MediaBox": {}, "CropBox": {}}
    for page, name, box in re.findall(r"^Page\s+(\d+) (MediaBox|CropBox):((?:\s+-?[\d.]+){4})", output, re.MULTILINE):
        boxes[name][int(page)] = tuple(map(float, box.split()))
    media, crop = boxes["MediaBox"], boxes["CropBox"]
    every = {page: (right - left, top - bottom) for page, (left, bottom, right, top) in media.items()}
    upright = {
        page: size
        for page, size in every.items()
        if media[page][:2] == (0, 0) and crop.get(page) == media[page] and page not in rotated
    }
    return PageSizes(every, upright)


def box_around(items: list, size: tuple[float, float]) -> Box:
    """The area of the page that holds all items, with a margin."""
    width, height = size
    left, right = min(i.x for i in items) / width, max(i.x + i.width for i in items) / width
    # PDF y grows upward
    top, bottom = 1 - max(i.y + i.height for i in items) / height, 1 - min(i.y for i in items) / height
    return (
        max(0, left - CROP_MARGIN),
        max(0, top - CROP_MARGIN),
        min(1, right + CROP_MARGIN),
        min(1, bottom + CROP_MARGIN),
    )


def crop_of(page: Page, items: list, size: tuple[float, float] | None) -> Box | None:
    """The area with the embedded figures and doubtful tables of a page.

    None (full page) whenever something else may need to be seen.
    """
    if not size or page.needs_ocr or page.lost_text or page.is_plain or looks_like_math(page.text):
        return None
    figures = [
        item
        for item in items
        if item.item_type == "image" and item.width * item.height >= MIN_FIGURE_SHARE * size[0] * size[1]
    ]
    if sum(map(is_figure, page_outline(page.text)[1])) > len(figures):  # a vector drawing, whose place is unknown
        return None
    if not all(page.doubtful_tables):  # a table of numbers only, which has no names to find it by
        return None
    names = set().union(*page.doubtful_tables)
    cells = [item for item in items if item.item_type != "image" and " ".join(item.text.split()) in names]
    if {" ".join(item.text.split()) for item in cells} != names:
        return None
    return box_around(figures + cells, size) if figures or cells else None


def crops(data: bytes, pages: dict[int, Page], sizes: dict[int, tuple[float, float]]) -> dict[int, Box | None]:
    """{page: area, or None for the full page}. `sizes` holds the pages on which text positions fit the picture."""
    items: dict[int, list] = {number: [] for number in pages}
    for item in call_inspector(pdf_inspector.extract_text_with_positions_bytes, data, list(pages)):
        items[item.page].append(item)
    return {number: crop_of(page, items[number], sizes.get(number)) for number, page in pages.items()}


def crop_dpi(area: Box, size: tuple[float, float]) -> int:
    """The resolution at which this area has CROP_PIXELS, within the limits."""
    square_inches = (area[2] - area[0]) * size[0] / 72 * (area[3] - area[1]) * size[1] / 72
    return min(MAX_DPI, max(DEFAULT_DPI, int((CROP_PIXELS / square_inches) ** 0.5)))
