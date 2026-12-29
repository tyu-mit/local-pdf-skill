"""The private folder for page pictures, and local-pdf clean."""

import argparse
import contextlib
import fcntl
import os
import re
import shutil
import stat
import time
from pathlib import Path

from local_pdf.output import UserError, brief

# A chat may still be reading younger pictures. An older run can belong to an open chat too; nothing here can know that.
BULK_MIN_AGE_MINUTES = 60
FOLDER_SETTING = "LOCAL_PDF_PAGES_DIR"
MOUNT_TABLE = Path("/proc/self/mountinfo")
RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")


def default_folder() -> Path:
    """The per-user folder of Linux with systemd, which is in RAM."""
    return Path(f"/run/user/{os.getuid()}")


def file_system_of(folder: Path) -> str | None:
    """The type of the mount that really holds this folder, for example 'tmpfs'. None without /proc, as on macOS."""
    if not MOUNT_TABLE.exists():
        return None
    types = {}  # mount point -> file system; the last mount on a point is the visible one
    for line in MOUNT_TABLE.read_text().splitlines():
        fields = line.split()
        mount_point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), fields[4])
        types[mount_point] = fields[fields.index("-") + 1]
    return next(types[str(parent)] for parent in (folder, *folder.parents) if str(parent) in types)


def check_in_ram(folder: Path) -> None:
    if file_system_of(folder) != "tmpfs" or not folder.is_dir():
        raise UserError(
            f"{folder} is not a folder in RAM (tmpfs), so page pictures have no default place here. "
            f"Set {FOLDER_SETTING} to an existing folder; if that folder is on a disk, the pictures are written to disk"
        )


def chosen_folder() -> Path | None:
    """The folder the user set, or None for the default."""
    setting = os.environ.get(FOLDER_SETTING)
    if not setting:
        return None
    folder = Path(setting)
    if not folder.is_absolute() or not folder.is_dir():
        raise UserError(f"{FOLDER_SETTING} must be the absolute path of an existing folder, not {brief(setting)}")
    return folder.resolve()


def check_own_folder(folder: Path) -> None:
    status = folder.lstat()
    if not stat.S_ISDIR(status.st_mode):
        raise UserError(f"{folder} is a symlink or not a folder; refusing to use it")
    if status.st_uid != os.getuid():
        raise UserError(f"{folder} belongs to another user; refusing to use it")


def pages_folder() -> Path:
    """The private folder of all runs. It stays when it is empty, so a cleanup never takes it from a render."""
    chosen = chosen_folder()
    parent = chosen or default_folder()
    if not chosen:
        check_in_ram(parent)
        check_own_folder(parent)
    base = parent / "local-pdf-pages"
    with contextlib.suppress(FileExistsError):
        base.mkdir(mode=0o700)
    check_own_folder(base)
    if not chosen:
        check_in_ram(base)
    base.chmod(0o700)
    return base


def disk_warning(folder: Path) -> str:
    """Empty if the pictures stay in RAM."""
    file_system = file_system_of(folder)
    if file_system == "tmpfs":
        return ""
    return f"the pictures are written to disk ({file_system or 'unknown file system'}), until clean removes them"


@contextlib.contextmanager
def locked(folder: Path, mode: int):
    """Hold a lock (flock) on a folder itself, so no lock file is needed."""
    handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(handle, mode)
        yield
    finally:
        os.close(handle)


@contextlib.contextmanager
def new_run():
    """A new run folder, locked until the pictures are finished. Removed if rendering fails."""
    base = pages_folder()
    folder = base / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.urandom(3).hex()}"
    with contextlib.ExitStack() as stack:
        # A bulk cleanup holds this lock alone, so it never sees a run folder without its own lock
        with locked(base, fcntl.LOCK_SH):
            folder.mkdir(mode=0o700)
            stack.enter_context(locked(folder, fcntl.LOCK_EX))
        try:
            yield folder
        except BaseException:
            shutil.rmtree(folder)
            raise
        os.utime(folder)  # the minimum age for bulk cleanup counts from here


def remove_run(folder: Path, base: Path) -> str:
    """Returns 'removed', 'gone' or 'busy'. Only for folders whose name is a run ID."""
    if folder.is_symlink():
        folder.unlink()  # the link itself, not what it points to
        return "removed"
    try:
        check_own_folder(folder)
        if folder.stat().st_dev != base.stat().st_dev:
            raise UserError(f"{folder} is on another file system; refusing to delete it")
        with locked(folder, fcntl.LOCK_EX | fcntl.LOCK_NB):
            shutil.rmtree(folder)  # does not follow symlinks
    except BlockingIOError:
        return "busy"
    except FileNotFoundError:  # another cleanup was faster
        return "gone"
    return "removed"


def age_in_minutes(folder: Path) -> float:
    """Since the last change of the run folder or a file in it."""
    try:
        return (time.time() - max(path.lstat().st_mtime for path in (folder, *folder.iterdir()))) / 60
    except (FileNotFoundError, NotADirectoryError):
        return 0


def command_clean(options: argparse.Namespace) -> None:
    is_bulk = options.run_id is None  # an empty run ID, as from an unset shell variable, is an error
    if not is_bulk and not RUN_ID.fullmatch(options.run_id):
        raise UserError("that is not a run ID; it looks like 20260131-120000-a1b2c3")
    base = pages_folder()
    if not is_bulk:
        result = remove_run(base / options.run_id, base)
        if result == "busy":
            raise UserError("this run is still being rendered; try again when render has finished")
        removed = int(result == "removed")
    else:
        minutes = options.older_than or BULK_MIN_AGE_MINUTES
        with locked(base, fcntl.LOCK_EX):
            old = [
                path
                for path in base.iterdir()
                if RUN_ID.fullmatch(path.name) and (path.is_symlink() or age_in_minutes(path) >= minutes)
            ]
            removed = [remove_run(path, base) for path in old].count("removed")
    left = list(base.iterdir())
    kept = ""
    if left and is_bulk:
        kept = f" Runs younger than {minutes} minutes are kept; remove your own with its run ID."
    print(f"Removed {removed} run(s). {len(left)} left.{kept}")
