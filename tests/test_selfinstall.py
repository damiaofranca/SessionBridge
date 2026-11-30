from __future__ import annotations

import os
from pathlib import Path

import pytest

from sessionbridge import selfinstall
from sessionbridge.errors import SessionBridgeError


def test_path_string_helpers(tmp_path):
    d = tmp_path / "bin"
    base = os.pathsep.join(["/a", "/b"])
    added = selfinstall.path_add(base, d)
    assert selfinstall.path_contains(added, d)
    assert selfinstall.path_add(added, d) == added  # idempotent
    assert selfinstall.path_remove(added, d) == base


def test_install_refuses_when_not_frozen():
    with pytest.raises(SessionBridgeError, match="downloaded executable"):
        selfinstall.install()


def test_install_and_uninstall_copy(tmp_path):
    src = tmp_path / "sessionbridge-download"
    src.write_bytes(b"binary")
    dest = tmp_path / "Programs" / "SessionBridge"
    r = selfinstall.install(dest, update_path=False, source=src)
    assert r.target == dest / selfinstall.exe_name()
    assert r.target.read_bytes() == b"binary"
    assert not r.path_changed
    # reinstall over an existing copy works (upgrade)
    src.write_bytes(b"binary v2")
    selfinstall.install(dest, update_path=False, source=src)
    assert r.target.read_bytes() == b"binary v2"
    selfinstall.uninstall(dest, update_path=False)
    assert not r.target.exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_install_makes_file_executable(tmp_path):
    src = tmp_path / "x"
    src.write_bytes(b"#!/bin/sh\n")
    r = selfinstall.install(tmp_path / "bin", source=src)
    assert os.access(r.target, os.X_OK)


@pytest.mark.skipif(os.name != "nt" or os.environ.get("CI") != "true", reason="edits the real user PATH; CI runners only")
def test_windows_user_path_round_trip(tmp_path):
    src = tmp_path / "sb.exe"
    src.write_bytes(b"MZ")
    dest = tmp_path / "Programs" / "SessionBridge"
    r = selfinstall.install(dest, source=src)
    assert r.path_changed and r.on_path
    assert selfinstall.path_contains(selfinstall._read_user_path()[0], dest)
    assert not selfinstall.install(dest, source=src).path_changed  # no duplicate entry
    selfinstall.uninstall(dest)
    assert not selfinstall.path_contains(selfinstall._read_user_path()[0], dest)
    assert not r.target.exists()


def test_default_dir_is_per_user():
    d = selfinstall.default_dir()
    assert str(Path.home()) in str(d) or "LOCALAPPDATA" in os.environ
