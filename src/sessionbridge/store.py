"""SessionBridge's own state: transfer manifests, backups and import staging."""

from __future__ import annotations

import secrets
from datetime import datetime
from pathlib import Path

from . import fsutil
from .errors import SelectionError
from .models import MigrationPlan


def new_id() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"


def resolve_id(available: list[str], wanted: str, what: str) -> str:
    if wanted in available:
        return wanted
    hits = [a for a in available if a.startswith(wanted) or a.endswith(wanted)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise SelectionError(f"No {what} matches '{wanted}'.")
    raise SelectionError(f"'{wanted}' matches several {what}s: {', '.join(hits)}")


class StateStore:
    def __init__(self, base: Path):
        self.base = Path(base)
        self.transfers_dir = self.base / "transfers"
        self.backups_dir = self.base / "backups"
        self.staging_dir = self.base / "staging"

    def save_transfer(self, plan: MigrationPlan) -> None:
        fsutil.write_json_atomic(self.transfers_dir / f"{plan.id}.json", plan.to_dict())

    def transfer_ids(self) -> list[str]:
        return [p.stem for p in fsutil.child_files(self.transfers_dir) if p.suffix == ".json"]

    def load_transfer(self, wanted: str) -> MigrationPlan:
        tid = resolve_id(self.transfer_ids(), wanted, "transfer")
        return MigrationPlan.from_dict(fsutil.read_json(self.transfers_dir / f"{tid}.json"))

    def list_transfers(self) -> list[MigrationPlan]:
        return [self.load_transfer(t) for t in self.transfer_ids()]
