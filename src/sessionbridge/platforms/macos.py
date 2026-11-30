from __future__ import annotations

from pathlib import Path

from .base import PlatformAdapter


class MacOSAdapter(PlatformAdapter):
    name = "macos"

    def _support(self) -> Path:
        return self.home / "Library" / "Application Support"

    def _platform_candidates(self) -> list[Path]:
        support = self._support()
        return [support / "Claude", support / "Claude-3p", *self._glob(support, "Claude*")]

    def _default_state_dir(self) -> Path:
        return self._support() / "SessionBridge"

    def is_desktop_process(self, name: str, exe: str, cmdline: str = "") -> bool:
        return "/claude.app/contents/" in exe.lower()
