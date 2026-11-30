"""Build a single-file ``sessionbridge`` executable for the current OS.

Usage:  python packaging/build.py
Output: dist/sessionbridge-<os>-<arch>[.exe]
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def target_name() -> str:
    system = {"Windows": "windows", "Darwin": "macos", "Linux": "linux"}[platform.system()]
    machine = platform.machine().lower()
    arch = {"amd64": "x64", "x86_64": "x64", "arm64": "arm64", "aarch64": "arm64"}.get(machine, machine)
    return f"sessionbridge-{system}-{arch}" + (".exe" if system == "windows" else "")


def main() -> None:
    name = target_name()
    stem = name.removesuffix(".exe")
    subprocess.run(
        [
            sys.executable, "-m", "PyInstaller",
            "--onefile", "--console", "--clean", "--noconfirm",
            "--name", stem,
            "--distpath", str(ROOT / "dist"),
            "--workpath", str(ROOT / "build" / "pyinstaller"),
            "--specpath", str(ROOT / "build"),
            str(ROOT / "packaging" / "entry.py"),
        ],
        check=True,
    )
    out = ROOT / "dist" / name
    print(f"built {out} ({out.stat().st_size / 1e6:.1f} MB)")
    shutil.rmtree(ROOT / "build", ignore_errors=True)


if __name__ == "__main__":
    main()
