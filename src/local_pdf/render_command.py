"""local-pdf render: pictures of some pages."""

import argparse
import struct
from pathlib import Path

from local_pdf.areas import DEFAULT_DPI, PARTS, Box, crop_dpi, crops, page_sizes
from local_pdf.document import extract_pages, open_pdf, parse_pages
from local_pdf.limits import MAX_MEGAPIXELS, limit
from local_pdf.output import UserError
from local_pdf.pictures import disk_warning, new_run
from local_pdf.poppler import run_poppler

RENDER_SECONDS = 120


def png_size(path: Path) -> tuple[int, int]:
    with path.open("rb") as file:
        return struct.unpack(">II", file.read(24)[16:])


def dpi_for(page: int, size: tuple[float, float], wanted: int | None, area: Box | None) -> int:
    """The resolution for this page. Refuses a picture above the limit, before anything is rendered."""
    square_inches = size[0] / 72 * size[1] / 72
    max_pixels = limit(MAX_MEGAPIXELS) * 1_000_000
    dpi = wanted or DEFAULT_DPI
    if area and not wanted:  # raised for a small area, but the whole page is rendered first, so it counts here
        dpi = max(DEFAULT_DPI, min(crop_dpi(area, size), int((max_pixels / square_inches) ** 0.5)))
    if square_inches * dpi**2 > max_pixels:
        raise UserError(
            f"page {page} would have {square_inches * dpi**2 / 1_000_000:.3g} megapixels at {dpi} dpi, "
            f"the limit is {limit(MAX_MEGAPIXELS)}; use a lower --dpi, or set {MAX_MEGAPIXELS} to a higher number"
        )
    return dpi


def render_page(source: str, page: int, dpi: int, area: Box | None, folder: Path) -> Path:
    target = folder / f"page-{page}"
    picture = target.with_name(target.name + ".png")
    options = ["-png", "-singlefile", "-r", str(dpi), "-f", str(page), "-l", str(page)]
    limits = {"seconds": RENDER_SECONDS, "env": {"TMPDIR": str(folder), "LC_ALL": "C.UTF-8"}, "cwd": folder}
    run_poppler("pdftoppm", [*options, source, str(target)], **limits)
    if area and picture.exists():  # the first picture gives the page size in pixels
        width, height = png_size(picture)
        left, right = int(area[0] * width), int(area[2] * width)
        top, bottom = int(area[1] * height), int(area[3] * height)
        crop = ["-x", str(left), "-y", str(top), "-W", str(right - left), "-H", str(bottom - top)]
        run_poppler("pdftoppm", [*options, *crop, source, str(target)], **limits)
    if not picture.exists():
        raise UserError(f"pdftoppm made no picture of page {page}")
    return picture


def command_render(options: argparse.Namespace) -> None:
    data, detected = open_pdf(options.file)
    numbers = parse_pages(options.pages, detected.page_count)
    if len(numbers) > options.max_pages:
        raise UserError(
            f"{len(numbers)} pages requested, the limit is {options.max_pages}. "
            "Render only the pages you need, or raise --max-pages"
        )
    sizes = page_sizes(data)
    if unknown := set(numbers) - set(sizes.every):
        raise UserError(f"pdfinfo gives no size for page {min(unknown)}, so it cannot be rendered safely")
    areas = dict.fromkeys(numbers, PARTS.get(options.part))
    if options.part == "auto":
        areas = crops(data, extract_pages(data, numbers), sizes.upright)
    resolutions = {
        number: dpi_for(number, sizes.every[number], options.dpi, areas[number] if options.part == "auto" else None)
        for number in numbers
    }
    source = str(Path(options.file).resolve())  # absolute, so it can never look like an option
    lines = []
    with new_run() as folder:
        for number in numbers:
            area = areas[number]
            picture = render_page(source, number, resolutions[number], area, folder)
            shown = "full page"
            if area:
                shown = "only its figure or table" if options.part == "auto" else f"{options.part} part"
            lines.append(f"Page {number}, {shown}: {picture} ({'x'.join(map(str, png_size(picture)))} px)")
    if warning := disk_warning(folder.parent):
        print(f"[local-pdf: {warning}]")
    print("\n".join([f"Run ID: {folder.name}", *lines]))
