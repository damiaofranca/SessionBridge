"""Entry point for the standalone executables built with PyInstaller."""

import sys
from pathlib import Path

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


def _double_click_flow() -> None:
    print("SessionBridge moves Claude Desktop conversations between accounts.")
    print("It is used from a terminal (PowerShell).\n")
    answer = input("Install it so you can type `sessionbridge` in any terminal? [Y/n] ").strip().lower()
    if answer in ("", "y", "yes", "s", "sim"):
        app(["install"], prog_name="sessionbridge", standalone_mode=False)
    else:
        here = Path(sys.executable)
        print("\nTo use it without installing, open PowerShell and run:\n")
        print(f'    & "{here}" scan\n')


if __name__ == "__main__":
    if _opened_by_double_click():
        try:
            _double_click_flow()
        except Exception as e:  # noqa: BLE001
            print(f"\nError: {e}")
        finally:
            input("\nPress Enter to close...")
    else:
        app(prog_name="sessionbridge")
