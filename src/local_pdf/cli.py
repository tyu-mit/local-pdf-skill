"""Read a local PDF in small steps, so that a language model spends little context on it. Offline, no OCR.

Order of use: inspect (map), search / read (text of a few pages), render (pictures of a few pages), clean.
"""

import argparse
import contextlib
import io
import os
import re
import sys

from local_pdf.areas import DEFAULT_DPI, MAX_DPI, PARTS
from local_pdf.inspect_command import command_inspect
from local_pdf.output import (
    ERROR_BYTES,
    ERROR_LINES,
    MAX_CHARS_LIMIT,
    TOTAL_BYTES,
    TOTAL_LINES,
    UserError,
    cut_with_notice,
)
from local_pdf.pictures import BULK_MIN_AGE_MINUTES, command_clean
from local_pdf.read_command import command_read
from local_pdf.render_command import command_render
from local_pdf.search_command import MANY_MATCHES, SNIPPET_UNIT_CHARS, command_search
from local_pdf.untrusted import without_invisible, without_markers


def whole_number(low: int, high: int):
    def parse(text: str) -> int:
        if not re.fullmatch(r"\d{1,9}", text, re.ASCII) or not low <= int(text) <= high:
            raise argparse.ArgumentTypeError(f"must be a whole number from {low} to {high}")
        return int(text)

    return parse


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="local-pdf", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, function, summary: str, has_file: bool = True) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=summary, description=summary, allow_abbrev=False)
        command.set_defaults(function=function)
        if has_file:
            command.add_argument("file", help="PDF file; write ./ before a name that starts with a dash")
        return command

    inspect = add(
        "inspect", command_inspect, "Map of the document: type, size, headings, captions, pages with figures or tables"
    )
    inspect.add_argument("--json", action="store_true")
    read = add("read", command_read, "Text of the given pages as compact Markdown")
    read.add_argument("--pages", required=True, help="for example 1-3 or 1,5,8-10")
    read.add_argument("--tables", action="store_true", help="only the tables and their captions")
    read.add_argument(
        "--max-chars",
        type=whole_number(200, MAX_CHARS_LIMIT),
        default=24_000,
        help="of text; for several pages, the marks between them count too",
    )
    read.add_argument(
        "--offset",
        type=whole_number(0, 10**8),
        default=0,
        help="start at this character of the page text; for one page that was cut",
    )
    search = add("search", command_search, "Find text in the whole document; prints short snippets with page numbers")
    search.add_argument(
        "--query",
        required=True,
        action="append",
        help="text to find, also inside words; case is ignored; can be given several times",
    )
    search.add_argument("--regex", action="store_true", help="treat every query as a regular expression")
    search.add_argument(
        "--context",
        type=whole_number(0, 10),
        help=f"lines (or pieces of about {SNIPPET_UNIT_CHARS} characters) around a match; "
        f"default 2, or 0 with more than {MANY_MATCHES} matches",
    )
    search.add_argument("--max-matches", type=whole_number(1, 200), default=20, help="for every query")
    search.add_argument("--max-chars", type=whole_number(200, MAX_CHARS_LIMIT), default=5_000)
    render = add("render", command_render, "Pictures (PNG) of the given pages")
    render.add_argument("--pages", required=True)
    render.add_argument(
        "--dpi",
        type=whole_number(50, MAX_DPI),
        help=f"default {DEFAULT_DPI}, more for a small area found by --part auto",
    )
    render.add_argument(
        "--part",
        choices=[*PARTS, "auto"],
        help="only a half or a quarter of each page, so that small print is shown larger; "
        "auto shows only the figure or the table to check, enlarged",
    )
    render.add_argument("--max-pages", type=whole_number(1, 20), default=4)
    clean = add(
        "clean",
        command_clean,
        f"Delete rendered pictures: one run, or all runs older than {BULK_MIN_AGE_MINUTES} minutes",
        has_file=False,
    )
    which = clean.add_mutually_exclusive_group()
    which.add_argument("run_id", nargs="?", help="the run ID printed by render")
    which.add_argument(
        "--older-than",
        type=whole_number(BULK_MIN_AGE_MINUTES, 10**6),
        metavar="MINUTES",
        help="another age for removing all runs",
    )
    return parser


def run_command() -> int:
    try:
        options = build_parser().parse_args()
        options.function(options)
    except UserError as error:
        print(f"local-pdf: {error}", file=sys.stderr)
        return 2
    except SystemExit as error:  # argparse: help or wrong usage
        return error.code or 0
    except Exception as error:  # a traceback could be long and hold text of the document
        print(f"local-pdf: internal error: {type(error).__name__}", file=sys.stderr)
        return 1
    return 0


@contextlib.contextmanager
def native_messages_dropped():
    """Send file descriptor 2 to /dev/null, because a panic of the Rust library prints there directly.

    call_inspector reports the panic in one line.
    """
    saved, null = os.dup(2), os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(null, 2)
        yield
    finally:
        os.dup2(saved, 2)
        os.close(saved)
        os.close(null)


def main() -> int:
    """Collect all output of the command and write it in one go, within the limits for stdout and stderr together."""
    os.umask(0o077)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), native_messages_dropped():
        code = run_command()
    errors = without_markers(without_invisible(err.getvalue()))  # messages of argparse repeat arguments as they are
    used_bytes = used_lines = 0
    for collected, target, max_bytes, max_lines in (
        (errors, sys.stderr, ERROR_BYTES, ERROR_LINES),
        (out.getvalue(), sys.stdout, TOTAL_BYTES, TOTAL_LINES),
    ):
        text = collected.encode(errors="backslashreplace").decode()  # file names may hold bytes that are no UTF-8
        shown = cut_with_notice(text, max_bytes - used_bytes, max_lines - used_lines)
        target.write(shown)
        target.flush()
        used_bytes, used_lines = used_bytes + len(shown.encode()), used_lines + shown.count("\n")
    return code
