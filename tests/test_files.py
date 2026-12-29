"""File names, broken files and page numbers."""

import re

import pytest
from reportlab.lib.pdfencrypt import StandardEncryption

from tests.pdfs import write_pdf
from tests.tool import run


def test_name_with_spaces_and_quotes(folder, five_pages):
    odd = folder / 'a b\'s "paper" $(touch pwned); x.pdf'
    odd.write_bytes(five_pages.read_bytes())
    assert "marker-2" in run("read", odd, "--pages", 2).stdout
    assert run("render", odd, "--pages", 1, "--dpi", 50, cwd=folder).returncode == 0
    assert not (folder / "pwned").exists()


@pytest.mark.parametrize("args", [("--pages", "1", "--", "-dash.pdf"), ("./-dash.pdf", "--pages", "1")])
def test_name_with_leading_dash(folder, five_pages, args):
    (folder / "-dash.pdf").write_bytes(five_pages.read_bytes())
    assert "marker-1" in run("read", *args, cwd=folder).stdout
    assert run("render", "--dpi", "50", *args, cwd=folder).returncode == 0


@pytest.mark.parametrize(
    "command", [("inspect",), ("read", "--pages", "1"), ("search", "--query", "x"), ("render", "--pages", "1")]
)
def test_missing_encrypted_and_wrong_files(folder, command):
    name, *options = command
    encrypted = write_pdf(folder / "locked.pdf", [["secret"]], encrypt=StandardEncryption("pw", strength=128))
    contents = {"junk.pdf": b"not a pdf", "empty.pdf": b"", "broken.pdf": b"%PDF-1.7\n1 0 obj << /Type /Catalog"}
    for file, content in contents.items():
        (folder / file).write_bytes(content)
    expected = {
        "missing.pdf": "file not found",
        encrypted: "encrypted",
        folder: "not a regular file",
        folder / "junk.pdf": "Not a PDF",
        folder / "empty.pdf": "cannot read",
        folder / "broken.pdf": "cannot read",
    }
    for file, message in expected.items():
        result = run(name, file, *options)
        assert result.returncode == 2, file
        assert message in result.stderr
        assert "Traceback" not in result.stderr
        assert result.stdout == ""


@pytest.mark.parametrize("spec", ["0", "5-2", "99", "abc", "", "1,,2", "-1", "1-", "1.5", "4-6", "\u0663", "1;ls"])
def test_bad_page_specs(five_pages, spec):
    for command in ("read", "render"):
        result = run(command, five_pages, f"--pages={spec}")
        assert result.returncode == 2
        assert result.stderr.startswith("local-pdf: ")


def test_only_requested_pages(five_pages):
    output = run("read", five_pages, "--pages", "2,4-5,4").stdout
    assert re.findall(r"<!-- Page (\d+) -->", output) == ["2", "4", "5"]
    assert re.findall(r"marker-(\d)", output) == ["2", "4", "5"]
