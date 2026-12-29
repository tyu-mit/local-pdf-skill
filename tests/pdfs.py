"""Synthetic PDFs. All text and numbers in them are invented."""

from pathlib import Path

from PIL import Image
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

A4 = (595, 842)
SYMBOLS = "\u2200\u2211\u2207\u221a\u2264"  # three bytes each in UTF-8
WIDE_FONT = "STSong-Light"  # a built-in PDF font with these symbols, so no font file is needed
ABLATION = [
    ["Variant", "F1 score", "Recall", "Peak force"],
    ["No shear input", "0.312", "51", "6.10"],
    ["Full model", "0.841", "", "84 2.35"],  # the last two numbers share one cell, and the cell before is empty
    ["No residual", "0.755", "", "66 4.42"],
    ["Frozen encoder", "0.428", "", "92 3.07"],
]
YEARS = [["2019", "2020", "2021"], ["7", "8", "15"], ["7", "", "1 234"], ["6", "9", "12"], ["3", "4", "18"]]


def write_pdf(path: Path, pages: list[list[str]], **options) -> Path:
    document = canvas.Canvas(str(path), pagesize=A4, **options)
    for lines in pages:
        for index, line in enumerate(lines):
            document.drawString(50, 800 - 14 * (index % 54), line)
        document.showPage()
    document.save()
    return path


def red_picture(folder: Path) -> str:
    path = folder / "red.png"
    Image.new("RGB", (200, 150), "red").save(path)
    return str(path)


def use_wide_font(document: canvas.Canvas, size: float) -> None:
    pdfmetrics.registerFont(UnicodeCIDFont(WIDE_FONT))
    document.setFont(WIDE_FONT, size)


def draw_heading(document: canvas.Canvas, y: float, text: str) -> None:
    document.setFont("Helvetica-Bold", 15)
    document.drawString(50, y, text)
    document.setFont("Helvetica", 9.6)


def draw_prose(document: canvas.Canvas, y: float, lines: int = 8, fact: str = "") -> None:
    document.setFont("Helvetica", 9.6)
    for index in range(lines):
        text = "The contact encoder reduces small pose errors when the object is light and slow."
        document.drawString(50, y - 13 * index, fact if fact and index == lines // 2 else text)


def draw_table(document: canvas.Canvas, rows: list[list[str]], y: float) -> None:
    document.setFont("Helvetica", 7.8)
    for index, row in enumerate(rows):
        for column, cell in enumerate(row):
            document.drawString(50 + 100 * column, y - 12 * index, cell)


def make_paper(folder: Path) -> Path:
    """Six pages: 1 abstract, 2 training, 3 formula and picture, 4 figure, 5 table with merged cells, 6 study."""
    path = folder / "paper.pdf"
    document = canvas.Canvas(str(path), pagesize=A4)
    draw_heading(document, 790, "Abstract")
    draw_prose(document, 760)
    document.showPage()
    draw_heading(document, 790, "4.1 Hardware")
    draw_prose(document, 760)
    draw_heading(document, 600, "4.2 Training Details")
    draw_prose(document, 570, fact="The pads were conditioned at 37 degrees Celsius before every session.")
    document.showPage()
    draw_heading(document, 790, "4.3 Score")
    draw_prose(document, 760)
    use_wide_font(document, 10)
    document.drawString(50, 600, "s(t) = \u2211 f(t) w(k) / \u221a v(t),  \u2207 s(t) \u2264 1,  s(t) \u2264 2")
    draw_prose(document, 560)
    document.drawImage(red_picture(folder), 60, 200, 200, 150)
    document.showPage()
    draw_heading(document, 790, "5.1 Latency")
    draw_prose(document, 760)
    document.drawImage(red_picture(folder), 60, 420, 200, 150)
    document.drawString(50, 400, "Figure 1: Latency of the methods on the controller.")
    document.showPage()
    draw_heading(document, 790, "5.2 Ablation Study")
    draw_prose(document, 760)
    draw_table(document, ABLATION, 600)
    draw_prose(document, 500)
    document.showPage()
    draw_heading(document, 790, "6 User Study")
    draw_prose(document, 760, fact="A group of 48 trained operators took part in the study.")
    document.save()
    return path


def make_numeric_table(path: Path, with_named_table: bool = False) -> Path:
    """A table without a single letter, in which a blank stands before a number such as '1 234'."""
    document = canvas.Canvas(str(path), pagesize=A4)
    draw_prose(document, 780)
    if with_named_table:
        draw_table(document, ABLATION, 640)
        draw_prose(document, 560)
    draw_table(document, YEARS, 400)
    draw_prose(document, 280)
    document.save()
    return path
