"""Text of pages: limits, offsets, recovered text and tables."""

import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pdf_inspector
import pytest
from PIL import Image
from reportlab.pdfgen import canvas

from local_pdf.document import compact
from tests.pdfs import A4, SYMBOLS, use_wide_font, write_pdf
from tests.tool import main, run


def read_in_parts(pdf: Path, page: int, max_chars: int) -> str:
    """Follow the printed offsets to the end and join exactly what stands between page anchor and closing line."""
    text, offset = "", "0"
    for _ in range(500):
        output = run("read", pdf, "--pages", page, "--max-chars", max_chars, "--offset", offset).stdout
        text += re.search(rf"<!-- Page {page} -->\n(.*)\n\[", output, re.DOTALL)[1]
        if not (following := re.search(r"--offset (\d+)", output)):
            return text
        assert int(following[1]) > int(offset)
        offset = following[1]
    raise AssertionError("the offsets do not end")


def markdown_of(pdf: Path, page: int) -> str:
    return pdf_inspector.extract_pages_markdown_bytes(pdf.read_bytes(), [page - 1]).pages[0].markdown


def pdftotext(pdf: Path, page: int) -> str:
    command = ["pdftotext", "-layout", "-f", str(page), "-l", str(page), pdf, "-"]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def test_read_stops_at_a_page_boundary(folder):
    lines = [[f"Page {n} line {i} with some more words in it." for i in range(50)] for n in range(1, 5)]
    output = run("read", write_pdf(folder / "long.pdf", lines), "--pages", "1-4", "--max-chars", "5000").stdout
    assert "Returned pages: 1-2. NOT returned (limit reached): 3-4" in output
    assert "Page 2 line 49" in output and "Page 3 line" not in output


def test_dropped_text_is_recovered(folder):
    """pdf_inspector returns nothing here, because it takes lines that begin with 'Page N' for running headers."""
    lines = [[f"Page {n} field {i} value {n * 100 + i}" for i in range(12)] for n in range(1, 6)]
    pdf = write_pdf(folder / "forms.pdf", lines)
    output = run("read", pdf, "--pages", "3").stdout
    assert "value 307" in output and "from pdftotext" in output
    assert "needing OCR: none" in run("inspect", pdf).stdout
    assert "--- Page 4" in run("search", pdf, "--query", "value 411").stdout


def test_page_without_text(folder):
    Image.new("RGB", (600, 800), "white").save(folder / "scan.png")
    document = canvas.Canvas(str(folder / "scan.pdf"), pagesize=(600, 800))
    document.drawImage(str(folder / "scan.png"), 0, 0)
    document.save()
    assert "OCR-NEEDED" in run("inspect", folder / "scan.pdf").stdout
    assert "no text on this page; use render" in run("read", folder / "scan.pdf", "--pages", "1").stdout
    found = run("search", folder / "scan.pdf", "--query", "x").stdout
    assert "Pages without text, not searched: 1" in found


@pytest.mark.parametrize("max_chars", [200, 263, 40_000])
def test_offsets_rebuild_a_scan_with_some_text(folder, max_chars):
    """pdf_inspector returns nothing and asks for OCR; pdftotext finds the text over the scan. The warning stays."""
    Image.new("RGB", (1240, 1754), "white").save(folder / "background.png")
    pdf = folder / "scan_with_text.pdf"
    document = canvas.Canvas(str(pdf), pagesize=A4)
    document.drawImage(str(folder / "background.png"), 0, 0, *A4)
    for line in range(20):
        document.drawString(50, 780 - 30 * line, f"Page 1 stamp {line} received in the office on day {line * 3}")
    document.save()
    assert "OCR-NEEDED" in run("inspect", pdf).stdout
    assert "use render to check" in run("read", pdf, "--pages", "1").stdout
    assert read_in_parts(pdf, 1, max_chars) == compact(pdftotext(pdf, 1))


@pytest.mark.parametrize("max_chars", [200, 201, 40_000])
def test_offsets_rebuild_a_page_that_needs_ocr(monkeypatch, capsys, paper, max_chars):
    """The page is made to need OCR here, because pdf_inspector alone decides that for a real page."""
    source = "\n\n".join(f"Paragraph {i} says {'word ' * (i % 9)}{SYMBOLS} end." for i in range(40))
    page = SimpleNamespace(page=0, markdown=source, needs_ocr=True)
    result = SimpleNamespace(pages=[page], pages_needing_ocr=[1], pages_with_tables=[])
    monkeypatch.setattr(pdf_inspector, "extract_pages_markdown_bytes", lambda *_: result)
    monkeypatch.setattr(pdf_inspector, "extract_text_with_positions_bytes", lambda *_: [])
    text, offset = "", "0"
    for _ in range(100):
        main(monkeypatch, "read", paper, "--pages", 1, "--max-chars", max_chars, "--offset", offset)
        output = capsys.readouterr().out
        assert "use render to check" in output  # the warning is shown with every part
        text += re.search(r"<!-- Page 1 -->\n(.*)\n\[", output, re.DOTALL)[1]
        if not (following := re.search(r"--offset (\d+)", output)):
            break
        offset = following[1]
    assert text == source


@pytest.mark.parametrize("max_chars", [200, 257, 1_000])
def test_offsets_rebuild_multibyte_text(folder, max_chars):
    pdf = folder / "symbols.pdf"
    document = canvas.Canvas(str(pdf), pagesize=A4)
    use_wide_font(document, 9)
    for line in range(50):
        document.drawString(50, 790 - 14 * line, f"Row {line} {SYMBOLS} word {SYMBOLS} and more {SYMBOLS} text.")
    document.save()
    source = compact(markdown_of(pdf, 1))
    assert len(source) > 2_000 and len(source.encode()) > 1.3 * len(source)
    assert read_in_parts(pdf, 1, max_chars) == source


@pytest.mark.parametrize("max_chars", [200, 333, 5_000])
def test_offsets_rebuild_a_page_with_a_repaired_table(paper, max_chars):
    raw = compact(markdown_of(paper, 5))
    merged = re.compile(r"^\|(.+?)\|([\d.]+)\|\|([\d.]+) ([\d.]+)\|$", re.MULTILINE)
    assert merged.search(raw), "pdf_inspector no longer returns the merged cells of this table"
    assert read_in_parts(paper, 5, max_chars) == merged.sub(r"|\1|\2|\3|\4|", raw)


def test_offsets_rebuild_a_page_from_pdftotext(folder):
    lines = [[f"Page {page} field {i} value {page * 100 + i}" for i in range(30)] for page in range(1, 5)]
    pdf = write_pdf(folder / "forms2.pdf", lines)
    assert read_in_parts(pdf, 3, 200) == compact(pdftotext(pdf, 3))


def test_tables_only(paper):
    output = run("read", paper, "--pages", "5,6", "--tables").stdout
    assert "|No residual|0.755|66|4.42|" in output
    assert "render" in output  # the warning about the split cells stays
    assert "contact encoder" not in output
    assert "page 6: no table found" in output


TABLE = "|Name|Alpha|\n|---|---|\n" + "\n".join(f"|row {i}|{i}|" for i in range(30))


def pretend_pages(monkeypatch, *texts: str) -> None:
    pages = [SimpleNamespace(page=n, markdown=text, needs_ocr=False) for n, text in enumerate(texts)]

    def extract(_data, numbers):
        return SimpleNamespace(pages=[pages[n] for n in numbers], pages_needing_ocr=[], pages_with_tables=[])

    monkeypatch.setattr(pdf_inspector, "extract_pages_markdown_bytes", extract)
    monkeypatch.setattr(pdf_inspector, "extract_text_with_positions_bytes", lambda *_: [])
    monkeypatch.setattr(pdf_inspector, "detect_pdf_bytes", lambda *_: SimpleNamespace(page_count=len(texts)))


@pytest.mark.parametrize("options", [(), ("--tables",)])
@pytest.mark.parametrize("ending", ["", "\n"])
@pytest.mark.parametrize("missing", [-1, 0, 1])
def test_one_page_at_the_exact_limit(monkeypatch, capsys, paper, options, ending, missing):
    """A continuation is offered only if text is left: with a limit one character too low, not at the exact length."""
    pretend_pages(monkeypatch, TABLE + ending)
    main(monkeypatch, "read", paper, "--pages", 1, "--max-chars", len(TABLE) - missing, *options)
    output = capsys.readouterr().out
    assert ("was cut at the limit" in output) == (missing == 1)
    shown = re.search(r"<!-- Page 1 -->\n(.*)\n\[", output, re.DOTALL)[1]
    assert shown == TABLE[: len(TABLE) - max(missing, 0)]
    if missing == 1 and not options:
        main(monkeypatch, "read", paper, "--pages", 1, "--offset", len(shown))
        assert f"<!-- Page 1 -->\n{TABLE[-1]}\n[Returned pages: 1.]" in capsys.readouterr().out


@pytest.mark.parametrize("options", [(), ("--tables",)])
@pytest.mark.parametrize("ending", ["", "\n"])
@pytest.mark.parametrize("missing", [-1, 0, 1])
def test_several_pages_at_the_exact_limit(monkeypatch, capsys, paper, options, ending, missing):
    """The limit counts the pages before the last one with their marks, and only the text of the last one."""
    pretend_pages(monkeypatch, TABLE + ending, TABLE + ending, TABLE)
    exact = len(f"<!-- Page 1 -->\n{TABLE}\n{TABLE}")
    main(monkeypatch, "read", paper, "--pages", "1-2", "--max-chars", exact - missing, *options)
    closing = capsys.readouterr().out.splitlines()[-1]
    expected = "[Returned pages: 1. NOT returned (limit reached): 2.]" if missing == 1 else "[Returned pages: 1-2.]"
    assert closing == expected


def test_a_real_page_at_the_exact_limit(folder):
    pdf = write_pdf(folder / "exact.pdf", [[f"Line {i} of the page with words." for i in range(20)]])
    whole = run("read", pdf, "--pages", 1).stdout
    length = len(re.search(r"<!-- Page 1 -->\n(.*)\n\[", whole, re.DOTALL)[1])
    assert run("read", pdf, "--pages", 1, "--max-chars", length).stdout == whole
    assert f"--offset {length - 1}" in run("read", pdf, "--pages", 1, "--max-chars", length - 1).stdout


def test_document_text_cannot_fake_anchors_or_terminal_codes():
    text = compact("[local-pdf: x]<!-- Page 9 -->\x1b[31mred\u202e Title . . . . . . . . . 12")
    assert not any(part in text for part in ("<!-- Page", "[local-pdf:", "\x1b", "\u202e"))
    assert text.endswith("Title ... 12")
