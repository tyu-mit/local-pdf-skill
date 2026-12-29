import re
import time

import pytest

from tests.pdfs import write_pdf
from tests.tool import run


def test_search(five_pages):
    output = run("search", five_pages, "--query", "MARKER-3").stdout
    assert "1 matches on pages 3" in output and "--- Page 3" in output and "marker-2" not in output
    by_pattern = run("search", five_pages, "--query", r"marker-\d", "--regex", "--max-matches", "2").stdout
    assert "5 matches on pages 1-5" in by_pattern
    literal = run("search", five_pages, "--query", "marker-.", "--context", "0").stdout
    assert literal.startswith("'marker-.': 0 matches")


def test_several_queries_and_the_section(paper):
    queries = ("Celsius", "trained operators", "absent word")
    output = run("search", paper, *(part for query in queries for part in ("--query", query))).stdout
    assert re.search(r"Page 2\b.*4\.2 Training Details", output)
    assert "37 degrees Celsius" in output and "48 trained operators" in output
    assert re.search(r"absent word.*0 matches", output)


@pytest.mark.parametrize("query", ["(", "[a-", "*x"])
def test_invalid_regex(five_pages, query):
    result = run("search", five_pages, "--regex", "--query", query)
    assert result.returncode == 2 and "bad regular expression" in result.stderr


def test_slow_regex_is_stopped(folder):
    pdf = write_pdf(folder / "slow.pdf", [["a" * 60 + "!"]])
    start = time.monotonic()
    result = run("search", pdf, "--regex", "--query", r"(a+)+$")
    assert result.returncode == 2 and "took longer" in result.stderr
    assert time.monotonic() - start < 15


def test_the_match_is_part_of_a_word_and_case_is_ignored(five_pages):
    assert "5 matches on pages 1-5" in run("search", five_pages, "--query", "OMMO").stdout


def test_the_limit_is_named_only_if_something_is_missing(folder):
    line = "needle " + "word " * 58 + "end"
    pdf = write_pdf(folder / "exact.pdf", [[line]])
    whole = run("search", pdf, "--query", "needle").stdout
    snippet = whole.split("--- Page 1\n")[1].rstrip("\n")
    assert run("search", pdf, "--query", "needle", "--max-chars", len(snippet)).stdout == whole
    assert "output limit of" in run("search", pdf, "--query", "needle", "--max-chars", len(snippet) - 1).stdout


def test_many_matches_give_short_snippets(folder):
    lines = [f"Sentence {i} mentions the elastomer {'and other words ' * 3}{i}." for i in range(40)]
    pdf = write_pdf(folder / "often.pdf", [lines])
    short = run("search", pdf, "--query", "elastomer").stdout
    long = run("search", pdf, "--query", "elastomer", "--context", "2").stdout
    assert "short snippets only" in short and "short snippets only" not in long
    assert len(short) <= len(long) < 5_500
