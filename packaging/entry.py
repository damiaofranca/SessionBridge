"""Entry point for the standalone executables built with PyInstaller."""

import sys

from sessionbridge.cli import app


def _opened_by_double_click() -> bool:
    """True when Windows Explorer started us (the console window closes on exit)."""
    if sys.platform != "win32" or len(sys.argv) > 1:
        return False
    try:
        import psutil

        return psutil.Process().parent().name().lower() == "explorer.exe"
    except Exception:  # noqa: BLE001
        return False


if __name__ == "__main__":
    if _opened_by_double_click():
        print("SessionBridge is a command-line tool. Open a terminal (PowerShell) in this folder and run:\n")
        print("    .\\sessionbridge-windows-x64.exe scan\n")
        try:
            app(["--help"], prog_name="sessionbridge", standalone_mode=False)
        finally:
            input("\nPress Enter to close...")
    else:
        app(prog_name="sessionbridge")
