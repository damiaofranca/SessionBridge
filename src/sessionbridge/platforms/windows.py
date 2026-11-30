from __future__ import annotations

from pathlib import Path

from .base import PlatformAdapter

_DESKTOP_EXE_MARKERS = (
    "/windowsapps/claude_",  # MSIX / Microsoft Store build
    "/anthropicclaude/",  # Squirrel installer build
)


class WindowsAdapter(PlatformAdapter):
    name = "windows"

    def _appdata(self) -> Path:
        return Path(self.env.get("APPDATA") or self.home / "AppData" / "Roaming")

    def _local(self) -> Path:
        return Path(self.env.get("LOCALAPPDATA") or self.home / "AppData" / "Local")

    def _platform_candidates(self) -> list[Path]:
        appdata, local = self._appdata(), self._local()
        out = [
            appdata / "Claude",
            appdata / "Claude-3p",
            local / "Claude",
            local / "Claude-3p",
            local / "Claude-Data",
        ]
        # MSIX build keeps per-package data in %LOCALAPPDATA%\Claude-Data\claude_<package id>
        out += self._glob(local / "Claude-Data", "*")
        # Virtualised AppData of packaged builds
        for pkg in self._glob(local / "Packages", "Claude_*"):
            out += [pkg / "LocalCache" / "Roaming" / "Claude", pkg / "LocalCache" / "Local" / "Claude"]
        return out

    def _default_state_dir(self) -> Path:
        return self._local() / "SessionBridge"

    def is_desktop_process(self, name: str, exe: str, cmdline: str = "") -> bool:
        if name.lower() != "claude.exe":
            return False
        e = exe.lower().replace("\\", "/")
        return any(m in e for m in _DESKTOP_EXE_MARKERS)
