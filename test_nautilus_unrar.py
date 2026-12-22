"""Unit tests for nautilus-unrar.py."""

from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest


def _load_extension_module():
    """Load nautilus-unrar.py with mocked gi.repository.Nautilus."""
    fake_gi = types.ModuleType("gi")
    fake_gi.require_version = MagicMock()

    class _DummyObject:
        pass

    class _DummyMenuProvider:
        pass

    class _DummyMenuItem:
        def __init__(self, **kwargs):
            self.kwargs = kwargs
            self._callbacks = {}

        def connect(self, signal, cb, *args):
            self._callbacks[signal] = (cb, args)

    fake_gobject = types.ModuleType("GObject")
    fake_gobject.Object = _DummyObject

    fake_nautilus = types.ModuleType("Nautilus")
    fake_nautilus.MenuProvider = _DummyMenuProvider
    fake_nautilus.MenuItem = _DummyMenuItem

    fake_repo = types.ModuleType("gi.repository")
    fake_repo.GObject = fake_gobject
    fake_repo.Nautilus = fake_nautilus

    with patch.dict(
        sys.modules,
        {
            "gi": fake_gi,
            "gi.repository": fake_repo,
        },
    ):
        spec = importlib.util.spec_from_file_location(
            "nautilus_unrar",
            Path(__file__).parent / "nautilus-unrar.py",
        )
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod


ext = _load_extension_module()


def test_uri_to_path():
    assert ext.uri_to_path("file:///home/user/My%20Archive.rar") == Path(
        "/home/user/My Archive.rar"
    )
    assert ext.uri_to_path("smb://server/share/file.rar") is None


def test_is_rar_file():
    assert ext.is_rar_file(Path("archive.rar"))
    assert ext.is_rar_file(Path("ARCHIVE.RAR"))
    assert ext.is_rar_file(Path("archive.bin"), mime_type="application/vnd.rar")
    assert not ext.is_rar_file(Path("archive.zip"), mime_type="application/zip")


def test_archive_stem_handles_multipart():
    assert ext.archive_stem(Path("/tmp/movie.rar")) == "movie"
    assert ext.archive_stem(Path("/tmp/movie.part1.rar")) == "movie"
    assert ext.archive_stem(Path("/tmp/movie.PART02.RAR")) == "movie"


def test_unique_directory(tmp_path: Path):
    base = tmp_path / "out"
    assert ext.unique_directory(base) == base
    base.mkdir()
    assert ext.unique_directory(base) == tmp_path / "out (1)"
    (tmp_path / "out (1)").mkdir()
    assert ext.unique_directory(base) == tmp_path / "out (2)"


def test_build_extract_command_unrar(tmp_path: Path):
    cmd = ext.build_extract_command(
        "/usr/bin/unrar",
        tmp_path / "a.rar",
        tmp_path / "dest",
    )
    assert cmd[:5] == ["/usr/bin/unrar", "x", "-o+", "-p-", "-y"]
    assert cmd[-1].endswith("/")


def test_build_extract_command_unar_with_password(tmp_path: Path):
    cmd = ext.build_extract_command(
        "/usr/bin/unar",
        tmp_path / "a.rar",
        tmp_path / "dest",
        password="secret",
    )
    assert cmd == [
        "/usr/bin/unar",
        "-force-overwrite",
        "-output-directory",
        str(tmp_path / "dest"),
        "-password",
        "secret",
        str(tmp_path / "a.rar"),
    ]


def test_extract_archive_retries_with_password(tmp_path: Path):
    archive = tmp_path / "locked.rar"
    archive.write_bytes(b"Rar!")
    dest = tmp_path / "dest"

    fail_proc = MagicMock(returncode=11, stderr="Incorrect password", stdout="")
    ok_proc = MagicMock(returncode=0, stderr="", stdout="")

    with (
        patch.object(ext.subprocess, "run", side_effect=[fail_proc, ok_proc]) as mock_run,
        patch.object(ext, "_prompt_password", return_value="hunter2") as mock_pw,
    ):
        ok, err = ext.extract_archive(archive, dest, "/usr/bin/unrar")

    assert ok is True
    assert err == ""
    mock_pw.assert_called_once_with("locked.rar")
    assert mock_run.call_count == 2
    assert "-phunter2" in mock_run.call_args_list[1][0][0]


def test_menu_provider_shows_items_only_for_rar(tmp_path: Path):
    rar = tmp_path / "test.rar"
    rar.write_bytes(b"Rar!")
    txt = tmp_path / "notes.txt"
    txt.write_text("hi")

    provider = ext.UnrarMenuProvider()

    rar_info = MagicMock()
    rar_info.get_uri.return_value = rar.as_uri()
    rar_info.get_mime_type.return_value = "application/vnd.rar"

    txt_info = MagicMock()
    txt_info.get_uri.return_value = txt.as_uri()
    txt_info.get_mime_type.return_value = "text/plain"

    items = provider.get_file_items([rar_info])
    assert [i.kwargs["label"] for i in items] == [
        "UnRAR Here",
        'UnRAR to "test/"',
        "UnRAR to...",
    ]

    assert provider.get_file_items([rar_info, txt_info]) == []
