"""Shared fixtures. Every test has its own picture folder, so no test can touch pictures of a real chat."""

from pathlib import Path

import pytest

from local_pdf import pictures
from tests.pdfs import make_paper, write_pdf


@pytest.fixture(autouse=True)
def pages(tmp_path, monkeypatch) -> Path:
    """The picture folder of this test, for the test itself and for the processes it starts."""
    parent = (tmp_path / "pictures").resolve()
    parent.mkdir()
    monkeypatch.setenv("LOCAL_PDF_PAGES_DIR", str(parent))
    monkeypatch.setattr(pictures, "default_folder", lambda: tmp_path / "no default folder in tests")
    return parent / "local-pdf-pages"


@pytest.fixture(scope="module")
def folder(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("pdf")


@pytest.fixture(scope="session")
def paper(tmp_path_factory) -> Path:
    return make_paper(tmp_path_factory.mktemp("paper"))


@pytest.fixture(scope="module")
def five_pages(folder) -> Path:
    pages = [[f"Body text of page number {n} with marker-{n}.", "Common words here."] for n in range(1, 6)]
    return write_pdf(folder / "five.pdf", pages)
