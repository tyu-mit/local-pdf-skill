"""Pictures of pages: size, privacy and the area shown by --part auto."""

import json
import re
import stat
from pathlib import Path

import pytest
from PIL import Image, ImageChops
from reportlab.pdfgen import canvas

from tests.pdfs import A4, red_picture
from tests.test_tables import page_map
from tests.tool import run

RUN_ID = re.compile(r"Run ID: (\S+)")
PICTURE = re.compile(r": (/.+\.png) \((\d+)x(\d+) px\)")


def test_pictures_are_private_and_clean_removes_one_run(five_pages, pages):
    first, second = (run("render", five_pages, "--pages", "1-2", "--dpi", "50").stdout for _ in range(2))
    pictures = [Path(name) for name, *_ in PICTURE.findall(first)]
    assert len(pictures) == 2 and pictures[0].parent.parent == pages
    assert {stat.S_IMODE(picture.stat().st_mode) for picture in pictures} == {0o600}
    assert {stat.S_IMODE(path.stat().st_mode) for path in (pages, pictures[0].parent)} == {0o700}
    assert run("clean", RUN_ID.search(first)[1]).returncode == 0
    assert [path.name for path in pages.iterdir()] == [RUN_ID.search(second)[1]]


def test_part_of_a_page(five_pages):
    output = run("render", five_pages, "--pages", "1", "--dpi", "72", "--part", "top-right").stdout
    _, width, height = PICTURE.search(output).groups()
    assert abs(int(width) - A4[0] * 0.55) < 3 and abs(int(height) - A4[1] * 0.55) < 3


def test_page_count_limit(five_pages):
    result = run("render", five_pages, "--pages", "1-5")
    assert result.returncode == 2 and "limit is 4" in result.stderr


@pytest.mark.parametrize(("x", "y"), [(40, 600), (330, 60), (200, 350), (0, 0)])
def test_auto_shows_the_figure_and_little_else(folder, x, y):
    """The figure is all red: the picture must hold all of it, with a small margin."""
    document = canvas.Canvas(str(folder / "figure.pdf"), pagesize=A4)
    document.drawString(50, 800, "Some text on this page.")
    document.drawImage(red_picture(folder), x, y, 200, 150)
    document.save()
    output = run("render", folder / "figure.pdf", "--pages", "1", "--part", "auto").stdout
    with Image.open(PICTURE.search(output)[1]) as picture:
        red = picture.convert("RGB").point(lambda value: 255 if value > 127 else 0)
    red_pixels = sum(count for count, color in red.getcolors() if color == (255, 0, 0))
    left, top, right, bottom = ImageChops.invert(red.getchannel("G")).getbbox()  # only white has green here
    assert abs((right - left) / (bottom - top) - 200 / 150) < 0.02  # nothing of the figure is cut off
    assert red_pixels / (red.width * red.height) > 0.6 and max(red.size) > 800


@pytest.mark.parametrize("change", ["rotate", "crop"])
def test_auto_shows_the_whole_page_if_positions_do_not_fit(folder, change):
    box = (50, 50, 500, 700) if change == "crop" else None
    document = canvas.Canvas(str(folder / "odd.pdf"), pagesize=A4, cropBox=box)
    if change == "rotate":
        document.setPageRotation(90)
    document.drawString(100, 500, "Some text on this page.")
    document.drawImage(red_picture(folder), 100, 200, 200, 150)
    document.save()
    assert page_map(folder / "odd.pdf")["crop"] is None


def test_auto_on_formulas_figures_and_tables(paper):
    flags = [page["flags"] for page in json.loads(run("inspect", paper, "--json").stdout)["pages"]]
    assert flags == [[], [], ["FIGURE", "MATH"], ["FIGURE"], ["TABLE", "TABLE-CHECK"], []]
    output = run("render", paper, "--pages", "3,4,5", "--part", "auto", "--dpi", "50").stdout
    assert "Page 3, full page: " in output  # not only its picture, because the place of the formula is unknown
    assert "Page 4, only its figure or table: " in output
    assert "Page 5, only its figure or table: " in output  # a table with split cells


def test_auto_shows_the_whole_page_with_a_vector_figure(folder):
    """A logo is embedded, but the captioned figure is drawn with lines, so its place is unknown."""
    document = canvas.Canvas(str(folder / "vector.pdf"), pagesize=A4)
    document.drawImage(red_picture(folder), 40, 640, 200, 150)
    for index, line in enumerate(("Figure 1: A photo of the robot.", "Figure 2: A drawn curve.")):
        document.drawString(50, 600 - 300 * index, line)
    document.line(300, 100, 500, 250)
    document.save()
    assert page_map(folder / "vector.pdf")["crop"] is None
