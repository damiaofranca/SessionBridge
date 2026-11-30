from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path


class PlatformAdapter:
    """OS-specific knowledge. Subclasses only list *candidate* locations; discovery keeps
    the ones that actually contain a ``claude-code-sessions`` folder, so nothing here is
    assumed to exist."""

    name = "generic"

    def __init__(self, env: Mapping[str, str] | None = None, home: Path | None = None):
        self.env = dict(os.environ if env is None else env)
        self.home = Path(home) if home is not None else Path.home()

    # -- Claude Desktop ----------------------------------------------------------------
    def desktop_root_candidates(self) -> list[Path]:
        extra = self.env.get("SESSIONBRIDGE_DESKTOP_ROOTS", "")
        return [Path(p) for p in extra.split(os.pathsep) if p] + self._platform_candidates()

    def _platform_candidates(self) -> list[Path]:
        return []

    def is_desktop_process(self, name: str, exe: str, cmdline: str = "") -> bool:
        """True if the process looks like the Claude Desktop app (not the Claude Code CLI)."""
        return False

    # -- Claude Code -------------------------------------------------------------------
    def claude_home(self) -> Path:
        v = self.env.get("CLAUDE_CONFIG_DIR")
        return Path(v) if v else self.home / ".claude"

    # -- SessionBridge's own state (manifests, backups) --------------------------------
    def state_dir(self) -> Path:
        v = self.env.get("SESSIONBRIDGE_HOME")
        return Path(v) if v else self._default_state_dir()

    def _default_state_dir(self) -> Path:
        return self.home / ".sessionbridge"

    @staticmethod
    def _glob(base: Path, pattern: str) -> list[Path]:
        try:
            return sorted(p for p in base.glob(pattern) if p.is_dir())
        except OSError:
            return []
