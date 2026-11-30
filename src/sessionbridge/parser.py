"""Session parser: read ``local_*.json`` metadata and locate the matching Claude Code history."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import fsutil
from .models import HistoryRef, Organization, Session

LOCAL_ID_RE = re.compile(r"^local_[A-Za-z0-9][A-Za-z0-9-]*$")
CLI_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*$")
PROJECT_DIR_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def encode_project_dir(cwd: str) -> str:
    """Claude Code's project folder name for a working directory.

    Every character that is not an ASCII letter or digit becomes ``-``:
    ``C:\\Users\\me\\proj`` -> ``C--Users-me-proj``; ``/home/me/my_proj`` -> ``-home-me-my-proj``.
    """
    return re.sub(r"[^A-Za-z0-9]", "-", cwd)


class HistoryIndex:
    """Finds ``<cliSessionId>.jsonl`` under ``<claude_home>/projects``.

    The project folder derived from the session's cwd is tried first; otherwise every
    project folder is indexed once (sessions can move folders, or cwd can be stale).
    """

    def __init__(self, claude_home: Path):
        self.projects = Path(claude_home) / "projects"
        self._index: dict[str, list[Path]] | None = None

    def _build(self) -> dict[str, list[Path]]:
        index: dict[str, list[Path]] = {}
        for proj in fsutil.child_dirs(self.projects):
            for f in fsutil.child_files(proj):
                if f.suffix == ".jsonl":
                    index.setdefault(f.stem, []).append(f)
        return index

    def locate(self, cli_id: str, cwd_candidates: list[str]) -> HistoryRef:
        for cwd in cwd_candidates:
            p = self.projects / encode_project_dir(cwd) / f"{cli_id}.jsonl"
            if fsutil.is_file(p):
                return self._ref(cli_id, p)
        if self._index is None:
            self._index = self._build()
        hits = self._index.get(cli_id)
        return self._ref(cli_id, hits[0]) if hits else HistoryRef(cli_id)

    @staticmethod
    def _ref(cli_id: str, jsonl: Path) -> HistoryRef:
        art = jsonl.parent / cli_id
        return HistoryRef(cli_id, jsonl, art if fsutil.is_dir(art) else None)


def _cwd_candidates(raw: dict[str, Any]) -> list[str]:
    out: list[str] = []
    place = raw.get("folderPlace") if isinstance(raw.get("folderPlace"), dict) else {}
    for v in (raw.get("cwd"), raw.get("originCwd"), place.get("cwd"), place.get("realPath")):
        if isinstance(v, str) and v and v not in out:
            out.append(v)
    return out


def parse_session(path: Path, org: Organization, index: HistoryIndex) -> Session:
    s = Session(local_id=path.stem, metadata_path=path, organization=org)
    if not LOCAL_ID_RE.match(path.stem):
        s.errors.append(f"unexpected metadata file name {path.name}")
    try:
        raw = fsutil.read_json(path)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        s.errors.append(f"unreadable metadata: {e}")
        return s
    if not isinstance(raw, dict):
        s.errors.append("metadata is not a JSON object")
        return s
    s.raw = raw

    if raw.get("sessionId") != path.stem:
        s.errors.append("sessionId inside the file does not match the file name")
    cli = raw.get("cliSessionId")
    if not isinstance(cli, str) or not CLI_ID_RE.match(cli):
        s.errors.append("missing or invalid cliSessionId")
        return s

    cwds = _cwd_candidates(raw)
    s.histories.append(index.locate(cli, cwds))
    # A resumed conversation may continue in a second transcript; include it when present.
    last = raw.get("lastAssistantCliSessionId")
    if isinstance(last, str) and last != cli and CLI_ID_RE.match(last):
        extra = index.locate(last, cwds)
        if extra.found:
            s.histories.append(extra)
    return s
