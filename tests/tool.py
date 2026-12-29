"""Run local-pdf: as its own process, or inside the test so that parts of it can be replaced."""

import subprocess
import sys

from local_pdf import cli

COMMAND = [sys.executable, "-m", "local_pdf"]


def run(*args, cwd=None, env=None) -> subprocess.CompletedProcess:
    command = [*COMMAND, *map(str, args)]
    return subprocess.run(command, check=False, capture_output=True, text=True, timeout=100, cwd=cwd, env=env)


def stream(*args) -> bytes:
    """Standard output and standard error together, as the shell tool of an agent counts them."""
    command = [*COMMAND, *args]
    return subprocess.run(command, check=False, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=100).stdout


def main(monkeypatch, *args) -> int:
    monkeypatch.setattr(sys, "argv", ["local-pdf", *map(str, args)])
    return cli.main()
