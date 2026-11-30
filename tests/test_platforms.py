from __future__ import annotations

import os
from pathlib import Path

import pytest

from sessionbridge import fsutil
from sessionbridge.discovery import find_data_roots
from sessionbridge.platforms import LinuxAdapter, MacOSAdapter, WindowsAdapter, get_adapter


def make_root(p: Path) -> Path:
    (p / "claude-code-sessions").mkdir(parents=True)
    return p


def test_get_adapter():
    assert isinstance(get_adapter("Windows"), WindowsAdapter)
    assert isinstance(get_adapter("Darwin"), MacOSAdapter)
    assert isinstance(get_adapter("Linux"), LinuxAdapter)


def test_linux_candidates(tmp_path):
    root = make_root(tmp_path / ".config" / "Claude")
    a = LinuxAdapter(env={}, home=tmp_path)
    assert [r.path for r in find_data_roots(a.desktop_root_candidates())] == [root]
    assert a.state_dir() == tmp_path / ".local" / "share" / "sessionbridge"


def test_linux_respects_xdg_and_flatpak(tmp_path):
    xdg = make_root(tmp_path / "xdg" / "Claude")
    flat = make_root(tmp_path / ".var" / "app" / "com.example.Claude" / "config" / "Claude")
    a = LinuxAdapter(env={"XDG_CONFIG_HOME": str(tmp_path / "xdg")}, home=tmp_path)
    assert {r.path for r in find_data_roots(a.desktop_root_candidates())} == {xdg, flat}


def test_macos_candidates(tmp_path):
    root = make_root(tmp_path / "Library" / "Application Support" / "Claude")
    a = MacOSAdapter(env={}, home=tmp_path)
    assert [r.path for r in find_data_roots(a.desktop_root_candidates())] == [root]


def test_windows_candidates_cover_msix_and_3p(tmp_path):
    local = tmp_path / "AppData" / "Local"
    msix = make_root(local / "Claude-Data" / "claude_pzs8sxrjxfjjc")
    third = make_root(local / "Claude-3p")
    classic = make_root(tmp_path / "AppData" / "Roaming" / "Claude")
    a = WindowsAdapter(env={"LOCALAPPDATA": str(local), "APPDATA": str(tmp_path / "AppData" / "Roaming")}, home=tmp_path)
    assert {r.path for r in find_data_roots(a.desktop_root_candidates())} == {msix, third, classic}


def test_explicit_roots_env_and_claude_home(tmp_path):
    r = make_root(tmp_path / "custom")
    a = LinuxAdapter(env={"SESSIONBRIDGE_DESKTOP_ROOTS": str(r), "CLAUDE_CONFIG_DIR": str(tmp_path / "cc")}, home=tmp_path)
    assert r in [x.path for x in find_data_roots(a.desktop_root_candidates())]
    assert a.claude_home() == tmp_path / "cc"


@pytest.mark.parametrize(
    "adapter,name,exe,expected",
    [
        (WindowsAdapter, "Claude.exe", r"C:\Program Files\WindowsApps\Claude_1.2.3_x64__pzs8sxrjxfjjc\app\Claude.exe", True),
        (WindowsAdapter, "claude.exe", r"C:\Users\me\AppData\Local\AnthropicClaude\app-1.0\claude.exe", True),
        (WindowsAdapter, "claude.exe", r"C:\Users\me\.local\bin\claude.exe", False),  # Claude Code CLI
        (MacOSAdapter, "Claude", "/Applications/Claude.app/Contents/MacOS/Claude", True),
        (MacOSAdapter, "claude", "/Users/me/.local/bin/claude", False),
        (LinuxAdapter, "claude-desktop", "/usr/bin/claude-desktop", True),
        (LinuxAdapter, "electron", "/usr/lib/claude-desktop/electron", True),
        (LinuxAdapter, "claude", "/home/me/.local/share/claude/versions/2.0/claude", False),
    ],
)
def test_desktop_process_detection(adapter, name, exe, expected):
    assert adapter(env={}, home=Path("/")).is_desktop_process(name, exe) is expected


@pytest.mark.skipif(os.name != "nt", reason="Windows long-path handling")
def test_long_paths_on_windows(tmp_path):
    deep = tmp_path / ("x" * 120) / ("y" * 120) / "file.jsonl"
    assert len(str(deep)) > 260
    fsutil.makedirs(deep.parent)
    src = tmp_path / "src.txt"
    src.write_text("hello")
    fsutil.copy_atomic(src, deep)
    assert fsutil.is_file(deep) and fsutil.sha256_file(deep) == fsutil.sha256_file(src)


def test_lp_is_identity_off_windows():
    if os.name != "nt":
        assert fsutil.lp("/a/b") == "/a/b"
