"""The whole output of one call, stdout and stderr together, stays within the stated limits."""

import json
import os
from types import SimpleNamespace

import pdf_inspector
import pytest
from reportlab.pdfgen import canvas

from local_pdf import cli
from local_pdf.output import ERROR_BYTES, ERROR_LINES, TOTAL_BYTES, TOTAL_LINES, UserError, cut_to_fit
from tests.pdfs import A4, SYMBOLS, use_wide_font, write_pdf
from tests.tool import main, run, stream

LONG = "\u6f22" * 30_000  # 90 kB in one argument


def assert_small(output: bytes) -> None:
    assert len(output) <= TOTAL_BYTES
    assert output.count(b"\n") <= TOTAL_LINES
    output.decode()  # raises if a character was cut
    assert b"Traceback" not in output


@pytest.fixture(scope="module")
def sparse(folder):
    document = canvas.Canvas(str(folder / "sparse.pdf"), pagesize=(200, 200))
    for number in range(1, 12_000):
        document.drawString(10, 100, "needle here" if number % 2 else "nothing here")
        document.showPage()
    document.save()
    return folder / "sparse.pdf"


@pytest.fixture(scope="module")
def symbols(folder):
    document = canvas.Canvas(str(folder / "symbols.pdf"), pagesize=A4)
    for number in range(12):
        use_wide_font(document, 6)
        for line in range(90):
            document.drawString(30, 810 - 8.5 * line, f"Row {number}.{line} " + f"{SYMBOLS} word " * 4)
        document.showPage()
    document.save()
    return folder / "symbols.pdf"


@pytest.mark.parametrize(
    "args",
    [
        ("search", "--query", "needle", "--max-matches", "200", "--max-chars", "40000"),
        ("search", "--query", "absent"),
        ("inspect",),
        ("inspect", "--json"),
        ("read", "--pages", "1-11999", "--max-chars", "40000"),
        ("read", "--pages", ",".join(map(str, range(1, 11_999, 2))), "--max-chars", "200"),
    ],
)
def test_very_many_pages(monkeypatch, sparse, args):
    monkeypatch.setenv("LOCAL_PDF_MAX_DOCUMENT_PAGES", "20000")
    name, *options = args
    output = stream(name, sparse, *options)
    assert_small(output)
    assert b"document pages" not in output


@pytest.mark.parametrize(
    "args",
    [
        ("inspect",),
        ("inspect", "--json"),
        ("read", "--pages", "1-12", "--max-chars", "40000"),
        ("read", "--pages", "2", "--max-chars", "40000"),
        ("search", "--query", SYMBOLS[:2], "--max-matches", "200", "--context", "10", "--max-chars", "40000"),
    ],
)
def test_multibyte_text(symbols, args):
    name, *options = args
    output = stream(name, symbols, *options)
    assert_small(output)
    assert SYMBOLS[:1].encode() in output or name == "inspect"


@pytest.mark.parametrize(
    "args",
    [
        ("read", "--pages", 1, "--max-chars", 40_000),
        ("search", "--query", "x", "--max-matches", 200, "--context", 10, "--max-chars", 40_000),
    ],
)
def test_more_than_2000_lines(monkeypatch, capsys, paper, args):
    page = SimpleNamespace(page=0, markdown="x\n" * 5_000, needs_ocr=True)
    result = SimpleNamespace(pages=[page], pages_needing_ocr=[1], pages_with_tables=[])
    monkeypatch.setattr(pdf_inspector, "extract_pages_markdown_bytes", lambda *_: result)
    monkeypatch.setattr(pdf_inspector, "detect_pdf_bytes", lambda *_: SimpleNamespace(page_count=1))
    name, *options = args
    main(monkeypatch, name, paper, *options)
    captured = capsys.readouterr()
    assert_small((captured.out + captured.err).encode())


@pytest.mark.parametrize(
    "args",
    [
        (LONG,),
        ("inspect", LONG),
        ("inspect", "\u6f22" * 300 + ".pdf"),
        ("inspect", "/".join(["\u6f22" * 80] * 16)),
        ("inspect", b"\xff\xfe.pdf"),
        ("read", "PAPER", "--pages", LONG),
        ("read", "PAPER", "--pages", "1", f"--{LONG}"),
        ("read", "PAPER", "--pages", "1", "--max-chars", LONG),
        ("search", "PAPER", "--query", LONG),
        ("search", "PAPER", "--regex", "--query", "(" + LONG),
        ("render", "PAPER", "--pages", "1", "--part", LONG),
        ("clean", LONG),
    ],
)
def test_errors_with_long_arguments(paper, args):
    assert_small(stream(*(paper if arg == "PAPER" else arg for arg in args)))


@pytest.mark.parametrize("line", ["x" * 99, "\u6f22" * 33, "x", ""])
@pytest.mark.parametrize("fails", [False, True])
def test_limits_are_exact_with_the_cut_notice(monkeypatch, capsys, line, fails):
    """Standard output and error are both far too long. The notice about the cut counts too."""

    def far_too_much(_options):
        print(f"{line}\n" * 60_000)
        if fails:
            raise UserError("\n".join(["y" * 200] * 500))

    monkeypatch.setattr(cli, "command_clean", far_too_much)
    main(monkeypatch, "clean")
    captured = capsys.readouterr()
    assert_small((captured.out + captured.err).encode())
    assert captured.out.endswith("\n[local-pdf: output cut at the limit]\n")
    assert len(captured.err.encode()) <= ERROR_BYTES and captured.err.count("\n") <= ERROR_LINES


def test_output_that_just_fits_is_not_cut(monkeypatch, capsys):
    for text in ("x\n" * TOTAL_LINES, "x" * (TOTAL_BYTES - 1) + "\n"):
        monkeypatch.setattr(cli, "command_clean", lambda _options, text=text: print(text, end=""))
        main(monkeypatch, "clean")
        assert capsys.readouterr().out == text


def test_cut_to_fit():
    wide, tall = "\u6f22" * 40_000, "x\n" * 5_000
    assert len(cut_to_fit(wide, 1_000, 10).encode()) == 999  # 333 whole characters of three bytes
    assert cut_to_fit(tall, 1_000, 10).count("\n") == 9
    assert cut_to_fit(tall, 1_000, 10, 5) == "x\nx\nx"


def test_messages_of_native_code_are_not_passed_on(monkeypatch, capfd, paper):
    """A Rust panic prints to file descriptor 2 directly, past Python."""

    class PanicException(BaseException):
        """Like the one of PyO3, it is no Exception."""

    def panic(*_):
        os.write(2, b"thread panicked\n" * 5_000)
        raise PanicException("panic")

    monkeypatch.setattr(pdf_inspector, "detect_pdf_bytes", panic)
    assert main(monkeypatch, "inspect", paper) == 2
    captured = capfd.readouterr()
    assert (captured.out, captured.err) == ("", "local-pdf: cannot read this PDF: panic\n")


def test_inspect_json_and_long_document(folder):
    pages = [[f"{n}.{i} Heading words of this section" for i in range(6)] for n in range(300)]
    assert len(run("inspect", write_pdf(folder / "many.pdf", pages)).stdout) < 6_500
    info = json.loads(run("inspect", write_pdf(folder / "two.pdf", [["a b c"], ["d e f"]]), "--json").stdout)
    assert (info["page_count"], info["pdf_type"], len(info["pages"])) == (2, "text_based", 2)
