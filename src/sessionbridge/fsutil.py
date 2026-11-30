"""File-system helpers: long-path safe IO, hashing and atomic copies.

Claude Code project folders encode the full working directory in their name, so on
Windows the history files routinely exceed the 260 character MAX_PATH limit. Every IO
call in SessionBridge therefore goes through :func:`lp`.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from pathlib import Path
from typing import Any

from .errors import IntegrityError

_CHUNK = 1024 * 1024
_TMP_SUFFIX = ".sessionbridge-tmp"


def lp(path: os.PathLike[str] | str) -> str:
    """Return a path string usable for IO, adding the Windows long-path prefix if needed."""
    s = os.fspath(path)
    if os.name != "nt":
        return s
    s = os.path.abspath(s)
    if s.startswith("\\\\?\\") or len(s) < 240:
        return s
    if s.startswith("\\\\"):
        return "\\\\?\\UNC\\" + s[2:]
    return "\\\\?\\" + s


def exists(p: os.PathLike[str] | str) -> bool:
    return os.path.exists(lp(p))


def is_file(p: os.PathLike[str] | str) -> bool:
    return os.path.isfile(lp(p))


def is_dir(p: os.PathLike[str] | str) -> bool:
    return os.path.isdir(lp(p))


def file_size(p: os.PathLike[str] | str) -> int:
    return os.path.getsize(lp(p))


def read_text(p: os.PathLike[str] | str) -> str:
    with open(lp(p), encoding="utf-8") as f:
        return f.read()


def makedirs(p: os.PathLike[str] | str) -> None:
    os.makedirs(lp(p), exist_ok=True)


def remove(p: os.PathLike[str] | str) -> None:
    os.remove(lp(p))


def rmtree(p: os.PathLike[str] | str) -> None:
    shutil.rmtree(lp(p), ignore_errors=True)


def child_dirs(p: Path) -> list[Path]:
    if not is_dir(p):
        return []
    with os.scandir(lp(p)) as it:
        return sorted(Path(p) / e.name for e in it if e.is_dir(follow_symlinks=False))


def child_files(p: Path) -> list[Path]:
    if not is_dir(p):
        return []
    with os.scandir(lp(p)) as it:
        return sorted(Path(p) / e.name for e in it if e.is_file(follow_symlinks=False))


def iter_files(root: Path) -> list[Path]:
    """All regular files below ``root`` (symlinks are not followed), sorted."""
    out: list[Path] = []
    stack = [Path(root)]
    while stack:
        d = stack.pop()
        with os.scandir(lp(d)) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False):
                    stack.append(d / e.name)
                elif e.is_file(follow_symlinks=False):
                    out.append(d / e.name)
    return sorted(out)


def sha256_file(p: os.PathLike[str] | str) -> str:
    h = hashlib.sha256()
    with open(lp(p), "rb") as f:
        for chunk in iter(lambda: f.read(_CHUNK), b""):
            h.update(chunk)
    return h.hexdigest()


def tmp_path_for(dst: Path) -> Path:
    return dst.with_name(f".{dst.name}{_TMP_SUFFIX}")


def copy_atomic(src: Path, dst: Path, expected_sha256: str | None = None) -> str:
    """Copy ``src`` to ``dst`` through a temp file + rename; return the SHA-256 written.

    If ``expected_sha256`` is given and the bytes read differ, nothing is written.
    """
    dst = Path(dst)
    makedirs(dst.parent)
    tmp = tmp_path_for(dst)
    h = hashlib.sha256()
    with open(lp(src), "rb") as fi, open(lp(tmp), "wb") as fo:
        for chunk in iter(lambda: fi.read(_CHUNK), b""):
            h.update(chunk)
            fo.write(chunk)
        fo.flush()
        os.fsync(fo.fileno())
    digest = h.hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        remove(tmp)
        raise IntegrityError(f"{src} changed while being copied (SHA-256 mismatch); nothing written")
    try:
        shutil.copystat(lp(src), lp(tmp))
    except OSError:
        pass
    os.replace(lp(tmp), lp(dst))
    return digest


def write_json_atomic(path: Path, data: Any) -> None:
    path = Path(path)
    makedirs(path.parent)
    tmp = tmp_path_for(path)
    with open(lp(tmp), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(lp(tmp), lp(path))


def read_json(path: Path) -> Any:
    return json.loads(read_text(path))


def same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))
