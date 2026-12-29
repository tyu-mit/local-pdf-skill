"""The folder for pictures: where it may be, and what clean removes."""

import fcntl
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from local_pdf import pictures
from local_pdf.output import UserError
from tests.tool import COMMAND, main, run

OLD_RUN = "20260101-000000-aaaaaa"


def mounts(monkeypatch, tmp_path, **file_systems: str) -> Path:
    """Pretend that tmp_path/NAME is a mount of the given file system. Returns tmp_path/default, the default folder."""
    lines = ["1 0 8:1 / / rw - ext4 /dev/root rw"]
    for number, (name, file_system) in enumerate(file_systems.items(), 2):
        path = tmp_path / name.replace("__", "/")
        path.mkdir(parents=True, exist_ok=True)
        lines.append(f"{number} 1 0:{number} / {path} rw,relatime shared:1 - {file_system} none rw")
    table = tmp_path / "mountinfo"
    table.write_text("\n".join(lines) + "\n")
    monkeypatch.setattr(pictures, "MOUNT_TABLE", table)
    monkeypatch.setattr(pictures, "default_folder", lambda: tmp_path / "default")
    return tmp_path / "default"


def make_run(base: Path, name: str, old: bool) -> Path:
    folder = base / name
    folder.mkdir(parents=True)
    (folder / "page-1.png").write_text("x")
    if old:
        for path in (folder / "page-1.png", folder):
            os.utime(path, (0, 0))
    return folder


# ---------- where the pictures go ----------


def test_default_is_the_folder_in_ram(monkeypatch, tmp_path, capsys, five_pages):
    default = mounts(monkeypatch, tmp_path, default="tmpfs")
    monkeypatch.delenv("LOCAL_PDF_PAGES_DIR")
    assert main(monkeypatch, "render", five_pages, "--pages", 1, "--dpi", 50) == 0
    output = capsys.readouterr().out
    assert f"{default}/local-pdf-pages/" in output and "disk" not in output


@pytest.mark.parametrize("case", ["on a disk", "missing", "no mount table"])
def test_without_ram_a_setting_is_required(monkeypatch, tmp_path, capsys, five_pages, case):
    default = mounts(monkeypatch, tmp_path, **({"default": "ext4"} if case == "on a disk" else {}))
    if case == "no mount table":  # as on macOS
        default.mkdir()
        monkeypatch.setattr(pictures, "MOUNT_TABLE", tmp_path / "absent")
    monkeypatch.delenv("LOCAL_PDF_PAGES_DIR")
    for args in (("render", five_pages, "--pages", 1), ("clean",)):
        assert main(monkeypatch, *args) == 2
        error = capsys.readouterr().err
        assert "Set LOCAL_PDF_PAGES_DIR" in error and "written to disk" in error and error.count("\n") == 1
    assert not default.exists() or not list(default.iterdir())


@pytest.mark.parametrize(("file_system", "warned"), [("tmpfs", False), ("ext4", True), (None, True)])
def test_a_chosen_folder_on_disk_is_named_as_such(monkeypatch, tmp_path, capsys, five_pages, file_system, warned):
    mounts(monkeypatch, tmp_path, pictures=file_system or "ext4")
    if not file_system:
        monkeypatch.setattr(pictures, "MOUNT_TABLE", tmp_path / "absent")
    assert main(monkeypatch, "render", five_pages, "--pages", 1, "--dpi", 50) == 0
    assert ("pictures are written to disk" in capsys.readouterr().out) == warned


@pytest.mark.parametrize("setting", ["relative/folder", "/no/such/folder"])
def test_a_wrong_setting_is_an_error(monkeypatch, five_pages, setting):
    monkeypatch.setenv("LOCAL_PDF_PAGES_DIR", setting)
    result = run("render", five_pages, "--pages", 1)
    assert result.returncode == 2 and "LOCAL_PDF_PAGES_DIR must be" in result.stderr


def test_a_disk_mounted_on_the_default_folder_is_refused(monkeypatch, tmp_path, five_pages):
    default = mounts(monkeypatch, tmp_path, default="tmpfs", **{"default__local-pdf-pages": "ext4"})
    monkeypatch.delenv("LOCAL_PDF_PAGES_DIR")
    old = make_run(default / "local-pdf-pages", OLD_RUN, old=True)
    for args in (("render", five_pages, "--pages", 1, "--dpi", 50), ("clean",), ("clean", old.name)):
        assert main(monkeypatch, *args) == 2, args
    assert list(old.parent.iterdir()) == [old]


def test_a_foreign_folder_is_refused(monkeypatch, tmp_path):
    pictures.check_own_folder(tmp_path)
    monkeypatch.setattr(pictures.os, "getuid", lambda: tmp_path.stat().st_uid + 1)
    with pytest.raises(UserError, match="another user"):
        pictures.check_own_folder(tmp_path)


# ---------- clean ----------


@pytest.mark.parametrize("bad", ["../x", "/etc", ".", f"{OLD_RUN}/.."])
def test_clean_takes_only_run_ids(bad):
    assert run("clean", bad).returncode == 2


@pytest.mark.parametrize(
    "arguments",
    [
        ("",),
        (" ",),
        ("--", ""),
        ("--older-than", ""),
        ("--older-than=",),
        ("--older-than", " "),
        ("", "--older-than", 60),
    ],
    ids=str,
)
def test_empty_values_are_no_bulk_cleanup(pages, arguments):
    """As from an unset shell variable: clean "$RUN_ID"."""
    sentinel = make_run(pages, OLD_RUN, old=True)
    result = run("clean", *arguments)
    assert (sentinel / "page-1.png").exists()
    assert result.returncode == 2 and "Traceback" not in result.stderr


def test_symlinks_are_not_followed(tmp_path, pages, five_pages):
    victim = tmp_path / "victim"
    victim.mkdir()
    (victim / "keep.txt").write_text("x")
    pages.symlink_to(victim)
    for args in (("clean",), ("render", five_pages, "--pages", 1)):
        result = run(*args)
        assert result.returncode == 2 and "symlink" in result.stderr
    pages.unlink()
    pages.mkdir()
    (pages / OLD_RUN).symlink_to(victim)
    assert run("clean").returncode == 0
    assert (victim / "keep.txt").exists() and not list(pages.iterdir())


def test_bulk_clean_leaves_young_locked_and_unknown_entries(pages):
    old, locked = (make_run(pages, name, old=True) for name in (OLD_RUN, "20260101-000000-cccccc"))
    young, other = make_run(pages, "20260101-000000-bbbbbb", old=False), make_run(pages, "notes", old=True)
    handle = os.open(locked, os.O_RDONLY)
    fcntl.flock(handle, fcntl.LOCK_EX)
    for args in (("clean",), ("clean", "--older-than", 120)):
        assert run(*args).returncode == 0
        assert not old.exists() and sorted(pages.iterdir()) == sorted([young, locked, other])
    assert run("clean", locked.name).returncode == 2  # a run that is still being rendered
    os.close(handle)
    assert run("clean", locked.name).returncode == 0
    assert sorted(pages.iterdir()) == sorted([young, other])


def test_render_and_bulk_clean_at_the_same_time(five_pages):
    """Several renders beside a loop of bulk cleanups: every render succeeds and its pictures are still there."""
    command = [*COMMAND, "render", str(five_pages), "--pages", "1,2", "--dpi", "50"]
    renders = [subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(8)]
    while any(process.poll() is None for process in renders):
        assert run("clean").returncode == 0
    for process in renders:
        output, error = process.communicate()
        assert process.returncode == 0, error
        names = re.findall(r": (/.+\.png) ", output)
        assert len(names) == 2 and all(Path(name).exists() for name in names)


def test_python_module_and_script_are_the_same_program():
    script = Path(sys.executable).with_name("local-pdf")
    assert subprocess.run([script, "--help"], check=True, capture_output=True, text=True).stdout == run("--help").stdout
