"""Install the standalone executable as ``sessionbridge`` on the user's PATH.

No administrator rights: the file goes to a per-user folder and only the user's PATH is
changed (Windows: HKCU\\Environment; macOS/Linux: ~/.local/bin, usually already on PATH).
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import fsutil
from .errors import SessionBridgeError


@dataclass
class InstallResult:
    target: Path
    path_changed: bool
    on_path: bool


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def default_dir() -> Path:
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local) / "Programs" / "SessionBridge"
    return Path.home() / ".local" / "bin"


def exe_name() -> str:
    return "sessionbridge.exe" if os.name == "nt" else "sessionbridge"


# ---------------------------------------------------------------------- PATH strings
def _norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.expandvars(p.strip().strip('"')))) if p.strip() else ""


def path_contains(value: str, directory: Path) -> bool:
    want = _norm(str(directory))
    return any(_norm(p) == want for p in value.split(os.pathsep))


def path_add(value: str, directory: Path) -> str:
    if path_contains(value, directory):
        return value
    parts = [p for p in value.split(os.pathsep) if p]
    return os.pathsep.join([*parts, str(directory)])


def path_remove(value: str, directory: Path) -> str:
    want = _norm(str(directory))
    return os.pathsep.join(p for p in value.split(os.pathsep) if p and _norm(p) != want)


# ---------------------------------------------------------------------- Windows user PATH
def _read_user_path() -> tuple[str, int]:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
        try:
            value, kind = winreg.QueryValueEx(k, "Path")
            return value, kind
        except FileNotFoundError:
            return "", winreg.REG_EXPAND_SZ


def _write_user_path(value: str, kind: int) -> None:
    import ctypes
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, "Path", 0, kind, value)
    # Tell Explorer so new terminals see the change without signing out.
    HWND_BROADCAST, WM_SETTINGCHANGE, SMTO_ABORTIFHUNG = 0xFFFF, 0x001A, 0x0002
    ctypes.windll.user32.SendMessageTimeoutW(
        HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment", SMTO_ABORTIFHUNG, 5000, ctypes.byref(ctypes.c_ulong())
    )


# ---------------------------------------------------------------------- install / uninstall
def install(directory: Path | None = None, *, update_path: bool = True, source: Path | None = None) -> InstallResult:
    if source is None:
        if not is_frozen():
            raise SessionBridgeError(
                "`install` is for the downloaded executable. When installed with pip, "
                "`sessionbridge` is already on your PATH."
            )
        source = Path(sys.executable)
    directory = Path(directory or default_dir())
    target = directory / exe_name()
    fsutil.makedirs(directory)
    if not fsutil.same_path(source, target):
        tmp = target.with_name(target.name + ".new")
        shutil.copy2(source, tmp)
        os.replace(tmp, target)
    if os.name != "nt":
        target.chmod(0o755)

    changed = False
    if os.name == "nt":
        if update_path:
            value, kind = _read_user_path()
            if not path_contains(value, directory):
                _write_user_path(path_add(value, directory), kind)
                changed = True
            on_path = True
        else:
            on_path = path_contains(os.environ.get("PATH", ""), directory)
    else:
        on_path = path_contains(os.environ.get("PATH", ""), directory)
    return InstallResult(target, changed, on_path)


def uninstall(directory: Path | None = None, *, update_path: bool = True) -> Path:
    directory = Path(directory or default_dir())
    target = directory / exe_name()
    if os.name == "nt" and update_path:
        value, kind = _read_user_path()
        if path_contains(value, directory):
            _write_user_path(path_remove(value, directory), kind)
    if fsutil.is_file(target):
        if fsutil.same_path(Path(sys.executable), target) and os.name == "nt":
            # A running .exe cannot delete itself on Windows: remove it right after we exit.
            subprocess.Popen(
                f'cmd /c ping -n 3 127.0.0.1 >nul & del /f /q "{target}" & rmdir "{directory}"',
                creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
        else:
            fsutil.remove(target)
            if os.name == "nt":
                try:
                    directory.rmdir()
                except OSError:
                    pass
    return target
