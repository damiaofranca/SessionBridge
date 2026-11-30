"""Platform adapters: where Claude keeps its data on each operating system."""

from __future__ import annotations

import platform as _platform
from collections.abc import Mapping
from pathlib import Path

from .base import PlatformAdapter
from .linux import LinuxAdapter
from .macos import MacOSAdapter
from .windows import WindowsAdapter

__all__ = ["PlatformAdapter", "LinuxAdapter", "MacOSAdapter", "WindowsAdapter", "get_adapter"]


def get_adapter(
    system: str | None = None, env: Mapping[str, str] | None = None, home: Path | None = None
) -> PlatformAdapter:
    system = system or _platform.system()
    cls = {"Windows": WindowsAdapter, "Darwin": MacOSAdapter, "Linux": LinuxAdapter}.get(
        system, LinuxAdapter
    )
    return cls(env=env, home=home)
