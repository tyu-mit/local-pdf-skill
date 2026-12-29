"""Poppler programs that are missing, fail or hang."""

import os
import subprocess
import time
from pathlib import Path

import pytest

from local_pdf import poppler, render_command
from tests.test_tables import one_page
from tests.tool import main, run

FAILURES = ["timeout", "exit code", "cannot start"]


def break_program(monkeypatch, name: str, failure: str) -> None:
    original = subprocess.run

    def replaced(command, *args, **options):
        if Path(command[0]).name != name:
            return original(command, *args, **options)
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, options.get("timeout"))
        if failure == "cannot start":
            raise PermissionError(13, "Permission denied")
        return subprocess.CompletedProcess(command, 3, b"", b"Syntax Error: broken")

    monkeypatch.setattr(poppler.subprocess, "run", replaced)


def fake_program(folder: Path, name: str, script: str) -> None:
    """Put a program of this name first on PATH."""
    program = folder / name
    program.write_text(f"#!/bin/sh\n{script}\n")
    program.chmod(0o755)


@pytest.mark.parametrize("failure", FAILURES)
def test_failing_pdftoppm_leaves_no_pictures(monkeypatch, capsys, pages, paper, failure):
    break_program(monkeypatch, "pdftoppm", failure)
    assert main(monkeypatch, "render", paper, "--pages", 1) == 2
    error = capsys.readouterr().err
    assert "pdftoppm" in error and "Traceback" not in error and error.count("\n") == 1
    assert not list(pages.iterdir())


@pytest.mark.parametrize("failure", FAILURES)
def test_failing_pdfinfo_does_not_stop_inspect(monkeypatch, capsys, paper, failure):
    break_program(monkeypatch, "pdfinfo", failure)
    assert main(monkeypatch, "inspect", paper) == 0
    assert "pdfinfo" in capsys.readouterr().out


@pytest.mark.parametrize("failure", FAILURES)
def test_failing_pdftotext_keeps_the_text_and_warns(monkeypatch, capsys, paper, failure):
    one_page(monkeypatch, "Only this is left.", "a" * 200)
    break_program(monkeypatch, "pdftotext", failure)
    assert main(monkeypatch, "read", paper, "--pages", 1) == 0
    output = capsys.readouterr().out
    assert "Only this is left." in output and "pdftotext" in output and "render" in output


def test_a_hanging_program_is_stopped_and_its_files_are_removed(monkeypatch, capsys, tmp_path, pages, paper):
    """A real process that hangs after it wrote the first picture."""
    (tmp_path / "bin").mkdir()
    pid_file = tmp_path / "pid"
    fake_program(
        tmp_path / "bin", "pdftoppm", f'echo $$ > "{pid_file}"\nfor last; do :; done\n: > "$last.png"\nexec sleep 60'
    )
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(render_command, "RENDER_SECONDS", 1)
    start = time.monotonic()
    assert main(monkeypatch, "render", paper, "--pages", 1) == 2
    assert time.monotonic() - start < 20
    assert capsys.readouterr().err == "local-pdf: pdftoppm took longer than 1 seconds\n"
    assert not list(pages.iterdir())
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)


def test_missing_poppler_names_the_package(monkeypatch, tmp_path, pages, paper):
    """Reading works without poppler; rendering says what to install."""
    monkeypatch.setenv("PATH", str(tmp_path))
    assert "contact encoder" in run("read", paper, "--pages", 1).stdout
    result = run("render", paper, "--pages", 1)
    assert result.returncode == 2 and result.stderr.count("\n") == 1
    assert "poppler-utils" in result.stderr and "brew install poppler" in result.stderr
    assert not pages.exists() or not list(pages.iterdir())
