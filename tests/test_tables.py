"""Merged table cells: repair, warning, flag and the area that is shown."""

import json
from types import SimpleNamespace

import pdf_inspector
import pytest

from local_pdf.document import extract_pages
from local_pdf.tables import MERGED_NOTE, REPAIRED_NOTE, fix_merged_cells
from tests.pdfs import make_numeric_table
from tests.tool import run

HEAD = "|a|b|c|\n|---|---|---|\n"


def one_page(monkeypatch, markdown: str, present: str = "") -> None:
    """pdf_inspector returns this Markdown for a page on which it also saw the letters of `present`."""
    page = SimpleNamespace(page=0, markdown=markdown, needs_ocr=False)
    result = SimpleNamespace(pages=[page], pages_needing_ocr=[], pages_with_tables=[1])
    text = SimpleNamespace(item_type="text", page=1, text=present, x=0, y=0, width=1, height=1)
    monkeypatch.setattr(pdf_inspector, "extract_pages_markdown_bytes", lambda *_: result)
    monkeypatch.setattr(pdf_inspector, "extract_text_with_positions_bytes", lambda *_: [text])


def page_map(pdf) -> dict:
    return json.loads(run("inspect", pdf, "--json").stdout)["pages"][0]


def test_certain_repair():
    assert fix_merged_cells(HEAD + "|x||84 2.35|")[:2] == (HEAD + "|x|84|2.35|", [REPAIRED_NOTE])


@pytest.mark.parametrize("row", ["|x||84 2.35 7|", "|x|84 2.35||"])
def test_numbers_that_do_not_fit_are_marked_and_not_guessed(row):
    assert fix_merged_cells(HEAD + row)[:2] == (HEAD + row, [MERGED_NOTE])


@pytest.mark.parametrize("rows", ["|x|84|2.35|\n|y||7|", "|x|3 4|5|"])
def test_a_table_without_merged_cells_gets_no_warning(rows):
    text, notes, doubtful = fix_merged_cells(HEAD + rows)
    assert (text, notes) == (HEAD + rows, []) and not doubtful


@pytest.mark.parametrize("cell", ["1 234", "12 345", "84 100", "1 234.5", "-1 234", "1 234 567", "12 345 0.5"])
def test_a_blank_cell_beside_a_grouped_number_is_not_filled(monkeypatch, paper, cell):
    table = f"|Name|Alpha|Beta|\n|---|---|---|\n|x||{cell}|\n|y|5|7|"
    one_page(monkeypatch, table)
    page = extract_pages(paper.read_bytes(), [1])[1]
    assert page.text == table and page.notes == [MERGED_NOTE]


def test_notes_do_not_hide_lost_text(monkeypatch, paper):
    """24 of 60 letters are left. The note about the repaired table must not count as page text."""
    one_page(monkeypatch, "|Name|Alpha|Beta|\n|---|---|---|\n|x||84 2.35|\n", "b" * 60)
    assert "Abstract" in extract_pages(paper.read_bytes(), [1])[1].text  # the pdftotext version of this page


def test_a_table_of_numbers_only_is_flagged(folder):
    """The warning of read and the flag of inspect belong together, also without any letter in the table."""
    pdf = make_numeric_table(folder / "years.pdf")
    output = run("read", pdf, "--pages", "1").stdout
    assert "|7||1 234|" in output and MERGED_NOTE in output
    assert "TABLE-CHECK" in page_map(pdf)["flags"]


def test_the_whole_page_is_shown_if_a_doubtful_table_cannot_be_found(folder):
    """The first table has names, by which it is found on the page. The second one has only numbers."""
    pdf = make_numeric_table(folder / "both.pdf", with_named_table=True)
    assert "TABLE-CHECK" in page_map(pdf)["flags"]
    assert page_map(pdf)["crop"] is None
    assert "Page 1, full page: " in run("render", pdf, "--pages", "1", "--part", "auto", "--dpi", "50").stdout
