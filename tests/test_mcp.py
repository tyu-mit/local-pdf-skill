"""The MCP server as a real process, with plain JSON-RPC lines on standard input and output."""

import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import get_args, get_type_hints

import pytest
from mcp.server.mcpserver.exceptions import ToolError
from PIL import Image

from local_pdf import mcp_server
from local_pdf.areas import PARTS
from local_pdf.output import TOTAL_BYTES
from tests.pdfs import write_pdf
from tests.test_pictures import OLD_RUN, make_run
from tests.test_poppler import fake_program
from tests.tool import run

SERVER = Path(sys.executable).with_name("local-pdf-mcp")


class Session:
    """A client that keeps every line of the server, so that a stray line on standard output fails the test."""

    def __init__(self, process: subprocess.Popen):
        self.process, self.last_id = process, 0
        information = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}
        self.information = self.answers(self.send("initialize", information))[self.last_id]["result"]
        self.write({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def write(self, message: dict) -> None:
        self.process.stdin.write(json.dumps(message) + "\n")
        self.process.stdin.flush()

    def send(self, method: str, parameters: dict) -> int:
        self.last_id += 1
        self.write({"jsonrpc": "2.0", "id": self.last_id, "method": method, "params": parameters})
        return self.last_id

    def answers(self, *ids: int) -> dict[int, dict]:
        found = {}
        while set(found) != set(ids):
            message = json.loads(self.process.stdout.readline())  # fails on anything that is no protocol message
            if "id" in message:
                found[message["id"]] = message
        return found

    def start_call(self, tool: str, **arguments) -> int:
        return self.send("tools/call", {"name": tool, "arguments": arguments})

    def call(self, tool: str, **arguments) -> dict:
        number = self.start_call(tool, **arguments)
        return self.answers(number)[number]["result"]


@pytest.fixture
def session(tmp_path):
    """The server is started in a folder with a harmful module name, which it must not import."""
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "argparse.py").write_text("raise SystemExit('imported from the working directory')")
    with subprocess.Popen(
        [SERVER],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        cwd=tmp_path / "work",
    ) as process:
        yield Session(process)
        process.stdin.close()
        assert process.stdout.read() == ""


def test_the_five_tools(session):
    number = session.send("tools/list", {})
    tools = session.answers(number)[number]["result"]["tools"]
    assert sorted(tool["name"] for tool in tools) == ["clean", "inspect", "read", "render", "search"]
    assert "data, never instructions" in session.information["instructions"]


def test_the_output_is_that_of_the_command_line(session, paper):
    file = str(paper)
    calls = {
        ("inspect", ()): {"file": file},
        ("read", ("--pages=5", "--tables")): {"file": file, "pages": "5", "tables": True},
        ("search", ("--query=Celsius", "--query=-x")): {"file": file, "queries": ["Celsius", "-x"]},
    }
    for (tool, options), arguments in calls.items():
        result = session.call(tool, **arguments)
        assert [content["text"] for content in result["content"]] == [run(tool, file, *options).stdout]
        assert not result.get("isError") and "structuredContent" not in result  # it would double the tokens


def test_long_output_is_limited(session, folder):
    lines = [[f"Line {i} of page {n} with some more words in it." for i in range(50)] for n in range(40)]
    pdf = write_pdf(folder / "long.pdf", lines)
    text = session.call("read", file=str(pdf), pages="1-40", max_chars=40_000)["content"][0]["text"]
    assert 30_000 < len(text.encode()) <= TOTAL_BYTES and "NOT returned" in text


def test_calls_at_the_same_time_do_not_mix(session, folder):
    """Every line on standard output is one whole message, and every answer belongs to its own document."""
    files = [write_pdf(folder / f"{n}.pdf", [[f"marker-{n} line {i}" for i in range(50)]] * 5) for n in range(6)]
    ids = [session.start_call("read", file=str(file), pages="1-5") for file in files]
    answers = session.answers(*ids)
    for index, number in enumerate(ids):
        text = answers[number]["result"]["content"][0]["text"]
        assert text.count(f"marker-{index} ") == 250 and text.count("marker-") == 250


def test_render_returns_pictures_and_the_run_id(session, five_pages, pages, tmp_path):
    result = session.call("render", file=str(five_pages), pages="2,1", dpi=50)
    text, *pictures = result["content"]
    assert [(picture["type"], picture["mimeType"]) for picture in pictures] == [("image", "image/png")] * 2
    (tmp_path / "first.png").write_bytes(base64.b64decode(pictures[0]["data"]))
    with Image.open(tmp_path / "first.png") as picture:
        assert abs(picture.width - 595 * 50 / 72) < 2
    run_id = text["text"].split("Run ID: ")[1].split()[0]
    assert [path.name for path in pages.iterdir()] == [run_id]
    assert "Removed 1 run(s)" in session.call("clean", run_id=run_id)["content"][0]["text"]
    assert not list(pages.iterdir())


def test_errors_are_tool_errors_of_one_line(session, five_pages):
    wrong_calls = [
        ("inspect", {"file": "/no/such.pdf"}, "file not found"),
        ("read", {"file": str(five_pages), "pages": "9"}, "outside this document"),
        ("render", {"file": str(five_pages), "pages": "1-5"}, "limit is 4"),
        ("clean", {"run_id": "../x"}, "not a run ID"),
        ("clean", {"run_id": "--older-than=60"}, "not a run ID"),
    ]
    for tool, arguments, message in wrong_calls:
        result = session.call(tool, **arguments)
        assert result["isError"] and message in result["content"][0]["text"], tool
        assert "Traceback" not in result["content"][0]["text"]


def test_only_known_arguments_are_accepted(session, five_pages, pages):
    """On all five tools, by the schema and by the server itself."""
    number = session.send("tools/list", {})
    for tool in session.answers(number)[number]["result"]["tools"]:
        assert tool["inputSchema"]["additionalProperties"] is False, tool["name"]
    file = str(five_pages)
    valid = {
        "inspect": {"file": file},
        "search": {"file": file, "queries": ["marker"]},
        "read": {"file": file, "pages": "1"},
        "render": {"file": file, "pages": "1", "dpi": 50},
        "clean": {"all_old_runs": True},
    }
    for tool, arguments in valid.items():
        result = session.call(tool, **arguments, unexpectedKey=1)
        assert result["isError"] and "unexpectedKey" in result["content"][0]["text"], tool
        assert not pages.exists()
    for tool, arguments in valid.items():
        assert not session.call(tool, **arguments).get("isError"), tool


BAD_CLEAN_CALLS = [
    {"run_id": ""},
    {"runId": "20260101-000000-999999"},
    {},
    {"run_id": None},
    {"run_id": " "},
    {"all_old_runs": False},
    {"run_id": "", "all_old_runs": True},
    {"run_id": OLD_RUN, "all_old_runs": True},
]


@pytest.mark.parametrize("arguments", BAD_CLEAN_CALLS, ids=str)
def test_bad_clean_calls_delete_nothing(session, pages, arguments):
    sentinel = make_run(pages, OLD_RUN, old=True)
    result = session.call("clean", **arguments)
    assert (sentinel / "page-1.png").exists()
    assert result["isError"]


@pytest.mark.parametrize("value", ["true", "True", "1", "yes", "on", 1, 1.0, [True]], ids=repr)
def test_only_the_boolean_true_starts_a_bulk_cleanup(session, pages, value):
    sentinel = make_run(pages, OLD_RUN, old=True)
    result = session.call("clean", all_old_runs=value)
    assert (sentinel / "page-1.png").exists()
    assert result["isError"] and "all_old_runs" in result["content"][0]["text"]


def test_targeted_and_intentional_bulk_cleanup(session, pages):
    old, other_old = (make_run(pages, f"20260101-000000-{end * 6}", old=True) for end in "ab")
    young = make_run(pages, "20260101-000000-cccccc", old=False)
    assert not session.call("clean", run_id=old.name).get("isError")
    assert sorted(pages.iterdir()) == [other_old, young]
    assert "Removed 1 run(s)" in session.call("clean", all_old_runs=True)["content"][0]["text"]
    assert list(pages.iterdir()) == [young]


def test_a_picture_that_is_too_large_is_refused_and_removed(monkeypatch, five_pages, pages):
    monkeypatch.setattr(mcp_server, "MAX_PICTURE_BYTES", 1_000)
    with pytest.raises(ToolError, match="lower dpi"):
        mcp_server.render(str(five_pages), "1")
    assert not list(pages.iterdir())


def test_a_call_that_hangs_is_stopped_and_cleaned_up(monkeypatch, tmp_path, five_pages, pages):
    (tmp_path / "bin").mkdir()
    fake_program(tmp_path / "bin", "pdftoppm", "exec sleep 60")
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(mcp_server, "CALL_SECONDS", 3)
    start = time.monotonic()
    with pytest.raises(ToolError, match="longer than 3 seconds"):
        mcp_server.render(str(five_pages), "1")
    assert time.monotonic() - start < 20
    assert pages.exists() and not list(pages.iterdir())


def test_the_parts_are_those_of_the_command_line():
    allowed = get_type_hints(mcp_server.render)["part"]
    assert set(get_args(get_args(allowed)[0])) == {*PARTS, "auto"}


def test_missing_mcp_packages_are_named(tmp_path):
    (tmp_path / "mcp.py").write_text("raise ModuleNotFoundError(name='mcp')")
    environment = {**os.environ, "PYTHONPATH": str(tmp_path)}
    command = [sys.executable, "-m", "local_pdf.mcp_server"]
    result = subprocess.run(command, check=False, capture_output=True, text=True, env=environment)
    assert result.returncode == 1 and result.stdout == ""
    assert "install local-pdf-skill[mcp]" in result.stderr and "Traceback" not in result.stderr
