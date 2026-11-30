from __future__ import annotations

from pathlib import Path

from .base import PlatformAdapter

_DESKTOP_MARKERS = ("claude-desktop", "/opt/claude/", "/usr/lib/claude/", "/claude.appimage")


class LinuxAdapter(PlatformAdapter):
    name = "linux"

    def _config(self) -> Path:
        return Path(self.env.get("XDG_CONFIG_HOME") or self.home / ".config")

    def _platform_candidates(self) -> list[Path]:
        config = self._config()
        return [
            config / "Claude",
            config / "Claude-3p",
            config / "claude-desktop",
            *self._glob(config, "Claude*"),
            # Flatpak sandboxes keep their own XDG config dir
            *self._glob(self.home / ".var" / "app", "*/config/Claude"),
        ]

    def _default_state_dir(self) -> Path:
        data = Path(self.env.get("XDG_DATA_HOME") or self.home / ".local" / "share")
        return data / "sessionbridge"

    def is_desktop_process(self, name: str, exe: str, cmdline: str = "") -> bool:
        n = name.lower()
        if n == "claude-desktop":
            return True
        haystack = f"{exe} {cmdline}".lower()
        return n in ("claude", "electron", "electron.bin") and any(
            m in haystack for m in _DESKTOP_MARKERS
        )
