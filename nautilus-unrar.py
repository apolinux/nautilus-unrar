#!/usr/bin/env python3
"""Nautilus extension for extracting RAR archives using unrar."""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, Iterable, Optional
from urllib.parse import unquote, urlparse

LOG_PATH = Path.home() / ".cache" / "nautilus-unrar.log"

RAR_MIME_TYPES = frozenset(
    {
        "application/vnd.rar",
        "application/x-rar",
        "application/x-rar-compressed",
    }
)

_MULTIPART_RE = re.compile(r"\.part\d+$", re.IGNORECASE)


def _get_logger() -> logging.Logger:
    logger = logging.getLogger("nautilus_unrar")
    if not logger.handlers:
        try:
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
            handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
            )
            logger.addHandler(handler)
            logger.setLevel(logging.INFO)
        except OSError:
            logger.addHandler(logging.NullHandler())
    return logger


def uri_to_path(uri: str) -> Optional[Path]:
    """Convert a file:// URI to a local Path, or None for non-local URIs."""
    parsed = urlparse(uri)
    if parsed.scheme != "file":
        return None
    return Path(unquote(parsed.path))


def is_rar_file(path: Path, mime_type: Optional[str] = None) -> bool:
    """Return True if the path/mime_type represents a RAR archive."""
    if mime_type and mime_type in RAR_MIME_TYPES:
        return True
    return path.suffix.lower() == ".rar"


def archive_stem(path: Path) -> str:
    """Return a clean folder name for a RAR archive (stripping .partN.rar too)."""
    stem = path.stem
    if path.suffix.lower() == ".rar":
        stem = _MULTIPART_RE.sub("", stem)
    return stem or "extracted"


def unique_directory(base_dir: Path) -> Path:
    """Return base_dir if it does not exist, otherwise base_dir (N)."""
    if not base_dir.exists():
        return base_dir
    counter = 1
    while True:
        candidate = base_dir.parent / f"{base_dir.name} ({counter})"
        if not candidate.exists():
            return candidate
        counter += 1


def find_unrar_binary() -> Optional[str]:
    """Locate unrar or unar in PATH."""
    for candidate in ("unrar", "unar"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def build_extract_command(
    binary: str,
    archive: Path,
    dest_dir: Path,
    password: Optional[str] = None,
) -> list[str]:
    """Build the CLI command to extract archive into dest_dir."""
    binary_name = Path(binary).name
    if binary_name == "unar":
        cmd = [binary, "-force-overwrite", "-output-directory", str(dest_dir)]
        if password is not None:
            cmd.extend(["-password", password])
        cmd.append(str(archive))
        return cmd

    # Official RarLab unrar
    pw_flag = f"-p{password}" if password is not None else "-p-"
    return [
        binary,
        "x",
        "-o+",
        pw_flag,
        "-y",
        "--",
        str(archive),
        f"{dest_dir}{os.sep}",
    ]


def _notify(title: str, body: str, urgency: str = "normal") -> None:
    """Send a desktop notification if notify-send is available."""
    if shutil.which("notify-send"):
        subprocess.run(
            ["notify-send", "-u", urgency, "-a", "Nautilus UnRAR", title, body],
            check=False,
        )


def _prompt_password(archive_name: str) -> Optional[str]:
    """Prompt the user for an archive password using zenity."""
    if not shutil.which("zenity"):
        return None
    result = subprocess.run(
        [
            "zenity",
            "--password",
            f"--title=Password Required — {archive_name}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout.rstrip("\n")


def _choose_directory(start_dir: Path) -> Optional[Path]:
    """Open a directory chooser dialog using zenity."""
    if not shutil.which("zenity"):
        return None
    result = subprocess.run(
        [
            "zenity",
            "--file-selection",
            "--directory",
            "--title=Select Extraction Folder",
            f"--filename={start_dir}{os.sep}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return Path(result.stdout.strip())


def _is_password_error(returncode: int, stderr: str, stdout: str) -> bool:
    """Heuristic check for password-protected / wrong-password exit status."""
    combined = f"{stdout}\n{stderr}".lower()
    if returncode == 11:
        return True
    return any(
        phrase in combined
        for phrase in (
            "incorrect password",
            "wrong password",
            "encrypted",
            "password",
        )
    )


def extract_archive(
    archive: Path,
    dest_dir: Path,
    binary: str,
) -> tuple[bool, str]:
    """Extract a single RAR archive into dest_dir, prompting for password if needed."""
    logger = _get_logger()
    dest_dir.mkdir(parents=True, exist_ok=True)
    password: Optional[str] = None

    for _attempt in range(3):
        cmd = build_extract_command(binary, archive, dest_dir, password=password)
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            logger.info("Extracted %s -> %s", archive, dest_dir)
            return True, ""

        if _is_password_error(proc.returncode, proc.stderr, proc.stdout):
            password = _prompt_password(archive.name)
            if password is None:
                return False, "Extraction cancelled (password required)."
            continue

        error_msg = (proc.stderr or proc.stdout or f"Exit code {proc.returncode}").strip()
        logger.error("Failed %s (rc=%s): %s", archive, proc.returncode, error_msg)
        return False, error_msg

    return False, "Incorrect password after 3 attempts."


def _run_extraction_job(
    archives: list[Path],
    dest_resolver: Callable[[Path], Path],
) -> None:
    """Run extraction for one or more archives."""
    logger = _get_logger()
    binary = find_unrar_binary()
    if not binary:
        logger.error("unrar/unar binary not found")
        _notify(
            "UnRAR Not Found",
            "Please install 'unrar' (sudo apt install unrar) to extract RAR files.",
            urgency="critical",
        )
        return

    zenity_proc: Optional[subprocess.Popen[str]] = None
    if shutil.which("zenity"):
        label = (
            f"Extracting {archives[0].name}..."
            if len(archives) == 1
            else f"Extracting {len(archives)} RAR archives..."
        )
        zenity_proc = subprocess.Popen(
            [
                "zenity",
                "--progress",
                "--pulsate",
                "--auto-close",
                "--no-cancel",
                "--title=Nautilus UnRAR",
                f"--text={label}",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )

    failures: list[str] = []
    try:
        for archive in archives:
            dest_dir = dest_resolver(archive)
            ok, err = extract_archive(archive, dest_dir, binary)
            if not ok:
                failures.append(f"{archive.name}: {err}")
    finally:
        if zenity_proc is not None:
            try:
                if zenity_proc.stdin:
                    zenity_proc.stdin.write("100\n")
                    zenity_proc.stdin.close()
                zenity_proc.wait(timeout=2)
            except Exception:
                zenity_proc.kill()

    if failures:
        _notify("Extraction Failed", "\n".join(failures), urgency="critical")
    elif len(archives) == 1:
        _notify("Extraction Complete", f"Extracted {archives[0].name}")
    else:
        _notify("Extraction Complete", f"Extracted {len(archives)} RAR archives")


def _spawn_worker(mode: str, archives: list[Path]) -> None:
    """Launch a detached Python worker process so Nautilus never blocks or stalls."""
    logger = _get_logger()
    script_path = str(Path(__file__).resolve())
    cmd = [sys.executable, script_path, "--worker", mode, *[str(p) for p in archives]]
    logger.info("Spawning worker: %s", cmd)
    subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _run_worker_cli(argv: list[str]) -> int:
    """Entry point when invoked as `--worker <mode> <archive>...`."""
    if len(argv) < 2:
        return 2
    mode = argv[0]
    archives = [Path(p) for p in argv[1:]]

    if mode == "here":
        _run_extraction_job(archives, lambda p: p.parent)
    elif mode == "subdir":
        _run_extraction_job(
            archives,
            lambda p: unique_directory(p.parent / archive_stem(p)),
        )
    elif mode == "choose":
        dest = _choose_directory(archives[0].parent)
        if dest is not None:
            _run_extraction_job(archives, lambda _p: dest)
    else:
        return 2
    return 0


if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "--worker":
    raise SystemExit(_run_worker_cli(sys.argv[2:]))

import gi

gi.require_version("GObject", "2.0")
from gi.repository import GObject, Nautilus  # type: ignore[attr-defined]


class UnrarMenuProvider(GObject.Object, Nautilus.MenuProvider):
    """Nautilus context menu provider for extracting RAR files."""

    def __init__(self) -> None:
        super().__init__()
        _get_logger().info("UnrarMenuProvider initialized")

    def _get_rar_paths(self, files: Iterable[Nautilus.FileInfo]) -> list[Path]:
        rar_paths: list[Path] = []
        for file_info in files:
            path = uri_to_path(file_info.get_uri())
            if path is None or path.is_dir():
                continue
            if is_rar_file(path, file_info.get_mime_type()):
                rar_paths.append(path)
        return rar_paths

    def get_file_items(
        self,
        files: list[Nautilus.FileInfo],
    ) -> list[Nautilus.MenuItem]:
        """Return context menu items when all selected files are RAR archives."""
        if not files:
            return []

        rar_paths = self._get_rar_paths(files)
        if len(rar_paths) != len(files):
            return []

        items: list[Nautilus.MenuItem] = []

        extract_here = Nautilus.MenuItem(
            name="UnrarExtension::ExtractHere",
            label="UnRAR Here",
            tip="Extract RAR archive contents into the current folder",
        )
        extract_here.connect("activate", self._on_extract_here, rar_paths)
        items.append(extract_here)

        if len(rar_paths) == 1:
            folder_name = archive_stem(rar_paths[0])
            sub_label = f'UnRAR to "{folder_name}/"'
        else:
            sub_label = "UnRAR Each to Separate Folder"

        extract_subdir = Nautilus.MenuItem(
            name="UnrarExtension::ExtractToSubdir",
            label=sub_label,
            tip="Extract RAR archive contents into a dedicated subfolder",
        )
        extract_subdir.connect("activate", self._on_extract_subdir, rar_paths)
        items.append(extract_subdir)

        extract_to = Nautilus.MenuItem(
            name="UnrarExtension::ExtractTo",
            label="UnRAR to...",
            tip="Choose a destination folder for extraction",
        )
        extract_to.connect("activate", self._on_extract_to, rar_paths)
        items.append(extract_to)

        return items

    def _on_extract_here(
        self,
        _menu_item: Nautilus.MenuItem,
        archives: list[Path],
    ) -> None:
        _spawn_worker("here", archives)

    def _on_extract_subdir(
        self,
        _menu_item: Nautilus.MenuItem,
        archives: list[Path],
    ) -> None:
        _spawn_worker("subdir", archives)

    def _on_extract_to(
        self,
        _menu_item: Nautilus.MenuItem,
        archives: list[Path],
    ) -> None:
        _spawn_worker("choose", archives)
