"""Run the command line programs of poppler, which is installed separately."""

import shutil
import subprocess
from pathlib import Path

from local_pdf.output import UserError

TEXT_SECONDS = 30  # pdftotext and pdfinfo


def run_poppler(name: str, arguments: list[str], seconds: int, **options) -> bytes:
    """Run a poppler program from PATH without a shell. Every kind of failure becomes a UserError of one line."""
    program = shutil.which(name)
    if not program:
        raise UserError(
            f"{name} was not found on PATH. Install poppler: "
            "'sudo apt install poppler-utils' on Debian and Ubuntu, 'brew install poppler' on macOS"
        )
    command = [str(Path(program).absolute()), *arguments]
    try:
        result = subprocess.run(command, capture_output=True, timeout=seconds, check=False, **options)
    except subprocess.TimeoutExpired:
        raise UserError(f"{name} took longer than {seconds} seconds") from None
    except OSError as error:
        raise UserError(f"{name} could not be started: {error.strerror or type(error).__name__}") from None
    if result.returncode:
        raise UserError(f"{name} failed with exit code {result.returncode}")
    return result.stdout
