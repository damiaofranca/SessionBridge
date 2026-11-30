"""Application layer: orchestrates discovery, parsing, migration, backups and bundles.

The CLI is a thin shell over :class:`SessionBridge`; a future GUI can use it directly.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import fsutil
from .backup import BackupManager
from .bundle import export_bundle, extract_bundle
from .discovery import find_accounts, find_data_roots, find_organizations, metadata_files
from .errors import SelectionError
from .migration import MigrationEngine
from .models import Check, DataRoot, MigrationPlan, Organization, Session
from .parser import HistoryIndex, parse_session
from .platforms import PlatformAdapter, get_adapter
from .process import find_running_desktop
from .store import StateStore, new_id


class SessionBridge:
    def __init__(
        self,
        *,
        adapter: PlatformAdapter | None = None,
        desktop_roots: list[Path] | None = None,
        claude_home: Path | None = None,
        state_dir: Path | None = None,
        desktop_checker: Callable[[], list[str]] | None = None,
    ):
        self.adapter = adapter or get_adapter()
        self._explicit_roots = [Path(p) for p in desktop_roots] if desktop_roots else None
        self.claude_home = Path(claude_home) if claude_home else self.adapter.claude_home()
        self.store = StateStore(Path(state_dir) if state_dir else self.adapter.state_dir())
        self.backups = BackupManager(self.store)
        self.engine = MigrationEngine(
            self.store, self.backups, desktop_checker or (lambda: find_running_desktop(self.adapter))
        )
        self._index: HistoryIndex | None = None

    # ------------------------------------------------------------------ discovery
    def roots(self) -> list[DataRoot]:
        candidates = self._explicit_roots if self._explicit_roots is not None else self.adapter.desktop_root_candidates()
        return find_data_roots(candidates)

    def organizations(self) -> list[Organization]:
        return [o for r in self.roots() for a in find_accounts(r) for o in find_organizations(a)]

    def history_index(self) -> HistoryIndex:
        if self._index is None:
            self._index = HistoryIndex(self.claude_home)
        return self._index

    def sessions(self, org: Organization) -> list[Session]:
        idx = self.history_index()
        return [parse_session(p, org, idx) for p in metadata_files(org)]

    def resolve_org(self, selector: str) -> Organization:
        """``<account>/<org>`` with UUID prefixes, or ``<account>`` when it has one org."""
        acct_sel, _, org_sel = selector.strip().lower().partition("/")
        orgs = self.organizations()
        matches = [
            o
            for o in orgs
            if o.account.uuid.lower().startswith(acct_sel) and o.uuid.lower().startswith(org_sel)
        ]
        if not matches:
            raise SelectionError(f"No account/organization matches '{selector}'. Run `sessionbridge scan`.")
        if len(matches) > 1:
            raise SelectionError(
                f"'{selector}' is ambiguous; use account/organization prefixes:\n  "
                + "\n  ".join(f"{o.ref}  ({o.account.root.path})" for o in matches)
            )
        return matches[0]

    def select_sessions(self, org: Organization, ids: list[str] | None, all_: bool) -> list[Session]:
        sessions = self.sessions(org)
        if all_:
            return sessions
        if not ids:
            raise SelectionError("Name one or more sessions (id prefix), or pass --all.")
        chosen: list[Session] = []
        for raw in ids:
            q = raw.strip().lower()
            q_local = q if q.startswith("local_") else f"local_{q}"
            hits = [
                s
                for s in sessions
                if s.local_id.lower().startswith(q_local)
                or (s.cli_session_id or "").lower().startswith(q)
            ]
            if not hits:
                raise SelectionError(f"No session in {org.short_ref} matches '{raw}'.")
            if len(hits) > 1:
                raise SelectionError(
                    f"'{raw}' matches several sessions: " + ", ".join(s.local_id for s in hits)
                )
            if hits[0] not in chosen:
                chosen.append(hits[0])
        return chosen

    # ------------------------------------------------------------------ transfers
    def ensure_desktop_closed(self) -> None:
        self.engine.ensure_desktop_closed()

    def plan_transfer(
        self,
        source: str,
        destination: str,
        ids: list[str] | None = None,
        all_: bool = False,
        *,
        on_conflict: str = "abort",
        allow_missing_history: bool = False,
    ) -> MigrationPlan:
        src = self.resolve_org(source)
        dst = self.resolve_org(destination)
        sessions = self.select_sessions(src, ids, all_)
        if not sessions:
            raise SelectionError(f"{src.short_ref} has no sessions.")
        return self.engine.plan_local(
            sessions, dst, on_conflict=on_conflict, allow_missing_history=allow_missing_history
        )

    def migrate(self, plan: MigrationPlan, *, dry_run: bool = False) -> list[Check]:
        return self.engine.execute(plan, dry_run=dry_run)

    def discard(self, plan: MigrationPlan) -> None:
        """Drop a plan that will not be executed (cleans import staging)."""
        if plan.staging and plan.status in ("planned", "dry-run"):
            fsutil.rmtree(Path(plan.staging))

    def transfer(self, tid: str) -> MigrationPlan:
        return self.store.load_transfer(tid)

    def transfers(self) -> list[MigrationPlan]:
        return self.store.list_transfers()

    def verify(self, tid: str) -> tuple[MigrationPlan, list[Check]]:
        plan = self.transfer(tid)
        return plan, self.engine.verify(plan)

    def undo(self, tid: str, *, force: bool = False) -> MigrationPlan:
        plan = self.transfer(tid)
        self.engine.undo(plan, force=force)
        return plan

    def confirm(self, tid: str, ids: list[str] | None = None) -> MigrationPlan:
        plan = self.transfer(tid)
        self.engine.confirm(plan, ids)
        return plan

    # ------------------------------------------------------------------ backups
    def backup_org(self, selector: str, *, with_history: bool = False) -> str:
        org = self.resolve_org(selector)
        paths: list[Path] = list(metadata_files(org))
        if with_history:
            for s in self.sessions(org):
                for h in s.histories:
                    if h.jsonl:
                        paths.append(h.jsonl)
                    if h.artifacts_dir:
                        paths += fsutil.iter_files(h.artifacts_dir)
        return self.backups.create(paths, f"manual backup of {org.ref}" + (" (+history)" if with_history else ""))

    def restore(self, bid: str) -> tuple[list[tuple[dict[str, Any], str]], str | None]:
        self.ensure_desktop_closed()
        return self.backups.restore(bid)

    # ------------------------------------------------------------------ bundles
    def export(
        self, source: str, ids: list[str] | None, all_: bool, out: Path, *, allow_missing_history: bool = False
    ) -> dict[str, Any]:
        org = self.resolve_org(source)
        sessions = self.select_sessions(org, ids, all_)
        if not sessions:
            raise SelectionError(f"{org.short_ref} has no sessions.")
        return export_bundle(sessions, out, allow_missing_history=allow_missing_history)

    def plan_import(
        self, bundle: Path, destination: str, *, on_conflict: str = "abort", allow_missing_history: bool = False
    ) -> MigrationPlan:
        dst = self.resolve_org(destination)
        staging = self.store.staging_dir / new_id()
        try:
            manifest = extract_bundle(Path(bundle), staging)
            return self.engine.plan_import(
                manifest, staging, dst, self.claude_home,
                on_conflict=on_conflict, allow_missing_history=allow_missing_history,
            )
        except BaseException:
            fsutil.rmtree(staging)
            raise
