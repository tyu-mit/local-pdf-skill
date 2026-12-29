"""Limits on file size, page count and pixels, and how to raise them."""

import pdf_inspector
import pytest
from reportlab.pdfgen import canvas

from local_pdf import areas
from tests.pdfs import write_pdf
from tests.tool import main, run

COMMANDS = [("inspect",), ("read", "--pages", "1"), ("search", "--query", "x"), ("render", "--pages", "1")]


@pytest.fixture(scope="module")
def poster(folder):
    """120 x 120 inches: 324 megapixels at 150 dpi, 9 megapixels at 25 dpi."""
    document = canvas.Canvas(str(folder / "poster.pdf"), pagesize=(8640, 8640))
    document.drawString(100, 100, "A very large page.")
    document.save()
    return folder / "poster.pdf"


def never(*_):
    raise AssertionError("the file was parsed")


@pytest.mark.parametrize("command", COMMANDS)
def test_file_size(monkeypatch, capsys, folder, command):
    pdf = folder / "large.pdf"
    write_pdf(pdf, [["Small text."]])
    pdf.write_bytes(pdf.read_bytes() + b"\n%" + b"x" * 1_100_000)
    name, *options = command
    monkeypatch.setenv("LOCAL_PDF_MAX_FILE_MB", "2")
    assert main(monkeypatch, name, pdf, *options) == 0
    capsys.readouterr()
    monkeypatch.setenv("LOCAL_PDF_MAX_FILE_MB", "1")
    monkeypatch.setattr(pdf_inspector, "detect_pdf_bytes", never)
    assert main(monkeypatch, name, pdf, *options) == 2
    error = capsys.readouterr().err
    assert "larger than 1 MB" in error and "LOCAL_PDF_MAX_FILE_MB" in error and error.count("\n") == 1


@pytest.mark.parametrize("command", COMMANDS)
def test_page_count(monkeypatch, capsys, five_pages, command):
    name, *options = command
    monkeypatch.setenv("LOCAL_PDF_MAX_DOCUMENT_PAGES", "5")
    assert main(monkeypatch, name, five_pages, *options) == 0
    capsys.readouterr()
    monkeypatch.setenv("LOCAL_PDF_MAX_DOCUMENT_PAGES", "4")
    monkeypatch.setattr(pdf_inspector, "extract_pages_markdown_bytes", never)
    assert main(monkeypatch, name, five_pages, *options) == 2
    error = capsys.readouterr().err
    assert "5 pages" in error and "LOCAL_PDF_MAX_DOCUMENT_PAGES" in error and error.count("\n") == 1


@pytest.mark.parametrize("part", [(), ("--part", "top"), ("--part", "auto")])
def test_pixels(poster, pages, part):
    result = run("render", poster, "--pages", 1, *part)
    assert result.returncode == 2 and result.stderr.count("\n") == 1
    assert "324 megapixels" in result.stderr and "LOCAL_PDF_MAX_MEGAPIXELS" in result.stderr
    assert "--dpi" in result.stderr
    assert not pages.exists() or not list(pages.iterdir())


def test_pixels_can_be_lowered_or_allowed(monkeypatch, five_pages):
    monkeypatch.setenv("LOCAL_PDF_MAX_MEGAPIXELS", "1")
    assert run("render", five_pages, "--pages", 1).returncode == 2  # 2.2 megapixels
    assert run("render", five_pages, "--pages", 1, "--dpi", 72).returncode == 0
    monkeypatch.setenv("LOCAL_PDF_MAX_MEGAPIXELS", "3")
    assert run("render", five_pages, "--pages", 1).returncode == 0


def test_a_page_of_unknown_size_is_not_rendered(monkeypatch, capsys, five_pages):
    monkeypatch.setattr(areas, "run_poppler", lambda *_, **__: b"Pages: 0")
    assert main(monkeypatch, "render", five_pages, "--pages", 2) == 2
    assert capsys.readouterr().err.startswith("local-pdf: pdfinfo gives no size for page 2")


def test_normal_documents_pass(folder):
    """An A4 page at the highest resolution, an A0 poster at the default one, and a thesis of 700 pages."""
    for name, size, dpi in (("a4.pdf", (595, 842), "300"), ("a0.pdf", (2384, 3370), "150")):
        document = canvas.Canvas(str(folder / name), pagesize=size)
        document.drawString(100, 100, "Text")
        document.save()
        assert run("render", folder / name, "--pages", 1, "--dpi", dpi).returncode == 0
    thesis = write_pdf(folder / "thesis.pdf", [[f"Chapter text {n}"] for n in range(700)])
    assert run("inspect", thesis).stdout.startswith("700 pages")


@pytest.mark.parametrize("value", ["0", "-3", "many", "1.5"])
def test_wrong_values(monkeypatch, five_pages, value):
    monkeypatch.setenv("LOCAL_PDF_MAX_FILE_MB", value)
    result = run("read", five_pages, "--pages", 1)
    assert result.returncode == 2 and "LOCAL_PDF_MAX_FILE_MB must be a whole number" in result.stderr
