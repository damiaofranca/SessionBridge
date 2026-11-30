"""Transfer bundles for moving conversations between computers.

A bundle is a zip with ``manifest.json`` plus files stored under opaque names
(``files/000001`` ...). Paths are rebuilt on import from validated manifest fields only,
so a crafted bundle cannot write outside the intended folders (no zip-slip).
"""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import re
import zipfile
from pathlib import Path
from typing import Any

from . import __version__, fsutil
from .errors import BundleError, IntegrityError
from .models import Session, now_iso
from .security import scan_for_credentials

BUNDLE_FORMAT = "sessionbridge-bundle/1"
_ARC_RE = re.compile(r"^files/\d{6}$")
_CHUNK = 1024 * 1024


def export_bundle(sessions: list[Session], out: Path, *, allow_missing_history: bool = False) -> dict[str, Any]:
    problems: list[str] = []
    for s in sessions:
        if not s.valid:
            problems.append(f"{s.local_id}: invalid metadata ({'; '.join(s.errors)})")
            continue
        for f in scan_for_credentials(s.raw):
            problems.append(f"{s.local_id}: credential-like data at {f.path}")
        if not s.history_complete and not allow_missing_history:
            problems.append(f"{s.local_id}: history not found (use --allow-missing-history)")
    if problems:
        raise BundleError("Cannot export:\n  " + "\n  ".join(problems))
    out = Path(out)
    if fsutil.exists(out):
        raise BundleError(f"{out} already exists; refusing to overwrite it.")

    files: dict[str, dict[str, Any]] = {}
    entries: list[dict[str, Any]] = []
    counter = itertools.count(1)
    tmp = out.with_name(out.name + ".partial")
    with zipfile.ZipFile(fsutil.lp(tmp), "w", compression=zipfile.ZIP_DEFLATED) as z:

        def add(path: Path) -> str:
            arc = f"files/{next(counter):06d}"
            h, size = hashlib.sha256(), 0
            with open(fsutil.lp(path), "rb") as fi, z.open(arc, "w", force_zip64=True) as fo:
                for chunk in iter(lambda: fi.read(_CHUNK), b""):
                    h.update(chunk)
                    size += len(chunk)
                    fo.write(chunk)
            files[arc] = {"sha256": h.hexdigest(), "size": size}
            return arc

        for s in sessions:
            hist = []
            for h in s.histories:
                if not h.found or h.jsonl is None:
                    hist.append({"cli_session_id": h.cli_session_id, "missing": True})
                    continue
                arts = []
                if h.artifacts_dir is not None:
                    for f in fsutil.iter_files(h.artifacts_dir):
                        rel = f.relative_to(h.artifacts_dir).as_posix()
                        arts.append({"rel": rel, "arc": add(f)})
                hist.append(
                    {
                        "cli_session_id": h.cli_session_id,
                        "project_dir": h.jsonl.parent.name,
                        "jsonl": add(h.jsonl),
                        "artifacts": arts,
                    }
                )
            entries.append(
                {
                    "local_id": s.local_id,
                    "title": s.title,
                    "source": s.organization.to_dict(),
                    "metadata": add(s.metadata_path),
                    "histories": hist,
                }
            )
        manifest = {
            "format": BUNDLE_FORMAT,
            "created_at": now_iso(),
            "tool_version": __version__,
            "sessions": entries,
            "files": files,
        }
        z.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
    os.replace(fsutil.lp(tmp), fsutil.lp(out))
    return manifest


def extract_bundle(bundle: Path, staging: Path) -> dict[str, Any]:
    """Validate and extract a bundle into ``staging``; every file's SHA-256 is checked."""
    try:
        z = zipfile.ZipFile(fsutil.lp(bundle))
    except (OSError, zipfile.BadZipFile) as e:
        raise BundleError(f"Not a readable bundle: {e}") from e
    with z:
        names = z.namelist()
        bad = [n for n in names if n != "manifest.json" and not _ARC_RE.match(n)]
        if bad or "manifest.json" not in names:
            raise BundleError(f"Unexpected bundle layout; refusing to import (entries: {bad[:5]})")
        try:
            manifest = json.loads(z.read("manifest.json"))
        except ValueError as e:
            raise BundleError(f"Invalid manifest.json: {e}") from e
        if not isinstance(manifest, dict) or manifest.get("format") != BUNDLE_FORMAT:
            raise BundleError("Unsupported bundle format.")
        files = manifest.get("files", {})
        for arc, info in files.items():
            if not _ARC_RE.match(arc) or arc not in names:
                raise BundleError(f"Manifest references a missing file {arc!r}.")
            dst = staging / arc
            fsutil.makedirs(dst.parent)
            h = hashlib.sha256()
            with z.open(arc) as fi, open(fsutil.lp(dst), "wb") as fo:
                for chunk in iter(lambda: fi.read(_CHUNK), b""):
                    h.update(chunk)
                    fo.write(chunk)
            if h.hexdigest() != info.get("sha256"):
                raise IntegrityError(f"Bundle file {arc} is corrupted (SHA-256 mismatch).")
        referenced = {e.get("metadata") for e in manifest.get("sessions", [])}
        for e in manifest.get("sessions", []):
            for h in e.get("histories", []):
                referenced.add(h.get("jsonl"))
                referenced.update(a.get("arc") for a in h.get("artifacts", []))
        referenced.discard(None)
        if not referenced <= set(files):
            raise BundleError("Manifest references files without a recorded hash.")
    return manifest
