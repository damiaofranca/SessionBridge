"""Detect a running Claude Desktop, which must be closed while files are changed."""

from __future__ import annotations

from .platforms import PlatformAdapter


def find_running_desktop(adapter: PlatformAdapter) -> list[str]:
    import psutil

    hits: list[str] = []
    for p in psutil.process_iter(["pid", "name", "exe", "cmdline"]):
        try:
            info = p.info
            name = info.get("name") or ""
            exe = info.get("exe") or ""
            cmdline = " ".join(info.get("cmdline") or [])
        except (psutil.Error, OSError):
            continue
        if adapter.is_desktop_process(name, exe, cmdline):
            hits.append(f"{name} (pid {p.pid})")
    return hits
