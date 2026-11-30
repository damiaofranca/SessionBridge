"""Backups: copies of files taken before anything is changed, with SHA-256 per file."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import fsutil
from .errors import IntegrityError, TransferError
from .models import now_iso
from .store import StateStore, new_id, resolve_id


class BackupManager:
    def __init__(self, store: StateStore):
        self.store = store

    def _dir(self, bid: str) -> Path:
        return self.store.backups_dir / bid

    def ids(self) -> list[str]:
        return [d.name for d in fsutil.child_dirs(self.store.backups_dir)]

    def create(self, paths: list[Path], reason: str) -> str:
        """Copy every existing path into a new backup. Files are stored under short
        numbered names (originals can exceed Windows MAX_PATH)."""
        bid = new_id()
        d = self._dir(bid)
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        for p in paths:
            p = Path(p)
            if str(p) in seen or not fsutil.is_file(p):
                continue
            seen.add(str(p))
            stored = f"files/{len(entries) + 1:06d}"
            sha = fsutil.copy_atomic(p, d / stored)
            entries.append(
                {"original": str(p), "stored": stored, "sha256": sha, "size": fsutil.file_size(p)}
            )
        fsutil.write_json_atomic(
            d / "index.json", {"id": bid, "created_at": now_iso(), "reason": reason, "entries": entries}
        )
        return bid

    def load(self, wanted: str) -> dict[str, Any]:
        bid = resolve_id(self.ids(), wanted, "backup")
        idx = self._dir(bid) / "index.json"
        if not fsutil.is_file(idx):
            raise TransferError(f"Backup {bid} has no index.json (incomplete backup).")
        return fsutil.read_json(idx)

    def list(self) -> list[dict[str, Any]]:
        out = []
        for bid in self.ids():
            try:
                out.append(self.load(bid))
            except Exception:  # noqa: BLE001 - listing must not fail on one bad backup
                continue
        return out

    def entry_for(self, bid: str, original: Path) -> dict[str, Any] | None:
        for e in self.load(bid)["entries"]:
            if fsutil.same_path(Path(e["original"]), original):
                return e
        return None

    def check(self, bid: str) -> None:
        """Raise IntegrityError if a stored file no longer matches its recorded hash."""
        idx = self.load(bid)
        for e in idx["entries"]:
            stored = self._dir(idx["id"]) / e["stored"]
            if not fsutil.is_file(stored) or fsutil.sha256_file(stored) != e["sha256"]:
                raise IntegrityError(f"Backup {idx['id']} is damaged: {e['original']}")

    def restore_entry(self, bid: str, entry: dict[str, Any]) -> str:
        idx = self.load(bid)
        return fsutil.copy_atomic(
            self._dir(idx["id"]) / entry["stored"], Path(entry["original"]), entry["sha256"]
        )

    def plan_restore(self, wanted: str) -> list[tuple[dict[str, Any], str]]:
        """(entry, action) for each file; action is 'unchanged', 'restore' or 'replace'."""
        idx = self.load(wanted)
        actions = []
        for e in idx["entries"]:
            p = Path(e["original"])
            if not fsutil.is_file(p):
                actions.append((e, "restore"))
            elif fsutil.sha256_file(p) == e["sha256"]:
                actions.append((e, "unchanged"))
            else:
                actions.append((e, "replace"))
        return actions

    def restore(self, wanted: str) -> tuple[list[tuple[dict[str, Any], str]], str | None]:
        """Restore every file of a backup. Current versions that would be replaced are
        backed up first (returned as the safety backup id), so a restore is reversible."""
        idx = self.load(wanted)
        self.check(idx["id"])
        actions = self.plan_restore(idx["id"])
        replaced = [Path(e["original"]) for e, a in actions if a == "replace"]
        safety = self.create(replaced, f"before restoring backup {idx['id']}") if replaced else None
        for e, a in actions:
            if a != "unchanged":
                self.restore_entry(idx["id"], e)
        return actions, safety
