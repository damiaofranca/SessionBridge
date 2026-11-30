"""Exceptions raised by SessionBridge. The CLI turns them into readable messages."""

from __future__ import annotations


class SessionBridgeError(Exception):
    """Base class for every expected, user-facing failure."""


class SelectionError(SessionBridgeError):
    """An account, organization or session selector matched nothing or too much."""


class PlanBlockedError(SessionBridgeError):
    """The plan has blocking issues, so it must not be executed."""


class DesktopRunningError(SessionBridgeError):
    def __init__(self, processes: list[str]):
        self.processes = processes
        shown = ", ".join(processes[:5]) + (" ..." if len(processes) > 5 else "")
        super().__init__(
            "Claude Desktop is running. Quit it completely (including the tray/menu-bar icon) "
            f"and try again. Detected: {shown}"
        )


class IntegrityError(SessionBridgeError):
    """A hash did not match what was expected."""


class TransferError(SessionBridgeError):
    """A transfer could not be executed, verified, confirmed or undone."""


class UndoConflictError(TransferError):
    def __init__(self, paths: list[str]):
        self.paths = paths
        super().__init__(
            "These destination files changed after the transfer (for example because Claude Desktop "
            "opened the conversation). Re-run with --force to back them up and undo anyway:\n  "
            + "\n  ".join(paths)
        )


class BundleError(SessionBridgeError):
    """A transfer bundle could not be written or read."""
