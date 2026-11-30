"""Migration engine: plan, execute (journaled + atomic), verify, undo and confirm transfers."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import fsutil
from .backup import BackupManager
from .errors import (
    DesktopRunningError,
    PlanBlockedError,
    TransferError,
    UndoConflictError,
)
from .models import (
    BLOCKED,
    CONFIRMED,
    COPY,
    FAILED,
    FILES_VERIFIED,
    METADATA_ONLY,
    OVERWRITE,
    SKIP_CONFLICT,
    SKIP_IDENTICAL,
    SKIPPED,
    Check,
    FileOp,
    Issue,
    MigrationPlan,
    Organization,
    Session,
    now_iso,
)
from .parser import CLI_ID_RE, LOCAL_ID_RE, PROJECT_DIR_RE
from .security import scan_for_credentials
from .store import StateStore, new_id

ON_CONFLICT = ("abort", "skip", "overwrite")

SHARED_HISTORY_NOTE = (
    "Same-computer transfer: the destination account will read the SAME history file as the "
    "source (nothing is duplicated). The original stays intact, but new messages sent from "
    "either account are appended to that shared transcript."
)


class MigrationEngine:
    def __init__(
        self,
        store: StateStore,
        backups: BackupManager,
        desktop_checker: Callable[[], list[str]],
    ):
        self.store = store
        self.backups = backups
        self.desktop_checker = desktop_checker

    # ------------------------------------------------------------------ safety
    def ensure_desktop_closed(self) -> None:
        running = self.desktop_checker()
        if running:
            raise DesktopRunningError(running)

    # ------------------------------------------------------------------ planning
    @staticmethod
    def _new_plan(mode: str, dest: Organization) -> MigrationPlan:
        plan = MigrationPlan(id=new_id(), mode=mode, created_at=now_iso(), destination=dest.to_dict())
        if not fsutil.is_dir(dest.dir):
            plan.issues.append(
                Issue("destination", f"Destination folder does not exist: {dest.dir}", True)
            )
        return plan

    @staticmethod
    def _decide(plan: MigrationPlan, sid: str, dst: Path, src_sha: str, on_conflict: str) -> str:
        if on_conflict not in ON_CONFLICT:
            raise ValueError(f"on_conflict must be one of {ON_CONFLICT}")
        if not fsutil.exists(dst):
            return COPY
        if fsutil.is_file(dst) and fsutil.sha256_file(dst) == src_sha:
            plan.issues.append(
                Issue("duplicate", f"{dst.name} is already in the destination (identical); skipped", False, sid)
            )
            return SKIP_IDENTICAL
        if on_conflict == "overwrite":
            plan.issues.append(
                Issue("conflict", f"{dst} differs and will be OVERWRITTEN (a backup is taken first)", False, sid)
            )
            return OVERWRITE
        if on_conflict == "skip":
            plan.issues.append(Issue("conflict", f"{dst} differs; skipped (--on-conflict skip)", False, sid))
            return SKIP_CONFLICT
        plan.issues.append(
            Issue(
                "conflict",
                f"{dst} already exists with different content. Use --on-conflict skip or overwrite.",
                True,
                sid,
            )
        )
        return BLOCKED

    def _check_metadata(self, plan: MigrationPlan, sid: str, raw: dict[str, Any] | None) -> None:
        for f in scan_for_credentials(raw or {}):
            plan.issues.append(
                Issue(
                    "credentials",
                    f"Metadata contains credential-like data at {f.path} ({f.reason}). "
                    "SessionBridge never transfers credentials.",
                    True,
                    sid,
                )
            )

    def plan_local(
        self,
        sessions: list[Session],
        dest: Organization,
        *,
        on_conflict: str = "abort",
        allow_missing_history: bool = False,
    ) -> MigrationPlan:
        """Same-computer transfer: copy metadata only; the history in ~/.claude is shared."""
        plan = self._new_plan("local", dest)
        seen: set[str] = set()
        for s in sessions:
            if s.local_id in seen:
                continue
            seen.add(s.local_id)
            entry: dict[str, Any] = {
                "local_id": s.local_id,
                "title": s.title,
                "source": s.organization.to_dict(),
                "cli_session_ids": [h.cli_session_id for h in s.histories],
                "history_paths": [str(h.jsonl) for h in s.histories if h.jsonl],
                "history_missing": [h.cli_session_id for h in s.histories if not h.found],
                "history_mode": "shared",
            }
            plan.sessions.append(entry)
            if not s.valid:
                for e in s.errors:
                    plan.issues.append(Issue("invalid-metadata", e, True, s.local_id))
                continue
            if fsutil.same_path(s.organization.dir, dest.dir):
                plan.issues.append(
                    Issue("same-location", "Source and destination are the same organization", True, s.local_id)
                )
                continue
            self._check_metadata(plan, s.local_id, s.raw)
            if entry["history_missing"]:
                plan.issues.append(
                    Issue(
                        "missing-history",
                        "History not found ("
                        + ", ".join(f"{c}.jsonl" for c in entry["history_missing"])
                        + "). Only the metadata would be copied, so the conversation would not open."
                        + ("" if allow_missing_history else " Use --allow-missing-history to copy it anyway."),
                        not allow_missing_history,
                        s.local_id,
                    )
                )
            cwd = s.cwd or ""
            if "scratch-workspaces" in cwd and s.organization.account.uuid in cwd:
                plan.issues.append(
                    Issue(
                        "account-scoped-cwd",
                        "The working folder is a scratch workspace of the source account; it stays "
                        "where it is and the destination account will use it from there.",
                        False,
                        s.local_id,
                    )
                )
            src_sha = fsutil.sha256_file(s.metadata_path)
            plan.source_hashes[str(s.metadata_path)] = src_sha
            dst = dest.dir / s.metadata_path.name
            plan.ops.append(
                FileOp(
                    "metadata",
                    s.local_id,
                    s.metadata_path,
                    dst,
                    src_sha,
                    fsutil.file_size(s.metadata_path),
                    self._decide(plan, s.local_id, dst, src_sha, on_conflict),
                )
            )
        if any(e["history_paths"] for e in plan.sessions):
            plan.issues.append(Issue("shared-history", SHARED_HISTORY_NOTE, False))
        return plan

    def plan_import(
        self,
        manifest: dict[str, Any],
        staging: Path,
        dest: Organization,
        claude_home: Path,
        *,
        on_conflict: str = "abort",
        allow_missing_history: bool = False,
    ) -> MigrationPlan:
        """Cross-computer transfer from an extracted bundle: metadata + history + artifacts."""
        plan = self._new_plan("import", dest)
        plan.staging = str(staging)
        projects = Path(claude_home) / "projects"

        def src_of(arc: str) -> Path:
            return staging / arc

        for e in manifest.get("sessions", []):
            lid = str(e.get("local_id", ""))
            entry: dict[str, Any] = {
                "local_id": lid,
                "title": e.get("title") or "(untitled)",
                "source": e.get("source", {}),
                "cli_session_ids": [],
                "history_paths": [],
                "history_missing": [],
                "history_mode": "copied",
            }
            plan.sessions.append(entry)
            if not LOCAL_ID_RE.match(lid):
                plan.issues.append(Issue("invalid-metadata", f"invalid session id {lid!r} in bundle", True, lid))
                continue
            meta_src = src_of(e["metadata"])
            try:
                raw = fsutil.read_json(meta_src)
            except (OSError, ValueError) as exc:
                plan.issues.append(Issue("invalid-metadata", f"unreadable metadata: {exc}", True, lid))
                continue
            if not isinstance(raw, dict) or raw.get("sessionId") != lid:
                plan.issues.append(Issue("invalid-metadata", "metadata does not match its session id", True, lid))
                continue
            self._check_metadata(plan, lid, raw)
            cwd = raw.get("cwd")
            if isinstance(cwd, str) and cwd and not Path(cwd).exists():
                plan.issues.append(
                    Issue(
                        "cwd-missing",
                        f"Working folder {cwd} does not exist on this computer; Claude Desktop may not "
                        "be able to continue the conversation there.",
                        False,
                        lid,
                    )
                )
            meta_dst = dest.dir / f"{lid}.json"
            sha = fsutil.sha256_file(meta_src)
            plan.source_hashes[str(meta_src)] = sha
            plan.ops.append(
                FileOp("metadata", lid, meta_src, meta_dst, sha, fsutil.file_size(meta_src),
                       self._decide(plan, lid, meta_dst, sha, on_conflict))
            )
            for h in e.get("histories", []):
                cli = str(h.get("cli_session_id", ""))
                entry["cli_session_ids"].append(cli)
                if h.get("missing"):
                    entry["history_missing"].append(cli)
                    continue
                proj = str(h.get("project_dir", ""))
                if not CLI_ID_RE.match(cli) or not PROJECT_DIR_RE.match(proj) or proj in (".", ".."):
                    plan.issues.append(Issue("invalid-metadata", f"unsafe history path in bundle ({proj}/{cli})", True, lid))
                    continue
                jsonl_dst = projects / proj / f"{cli}.jsonl"
                entry["history_paths"].append(str(jsonl_dst))
                files = [("history", h["jsonl"], jsonl_dst)]
                for a in h.get("artifacts", []):
                    parts = str(a.get("rel", "")).split("/")
                    if not parts or any(p in ("", ".", "..") or any(c in p for c in '\\:*?"<>|\0') for p in parts):
                        plan.issues.append(Issue("invalid-metadata", f"unsafe artifact path {a.get('rel')!r}", True, lid))
                        continue
                    files.append(("artifact", a["arc"], projects / proj / cli / Path(*parts)))
                for kind, arc, dst in files:
                    src = src_of(arc)
                    sha = fsutil.sha256_file(src)
                    plan.source_hashes[str(src)] = sha
                    plan.ops.append(
                        FileOp(kind, lid, src, dst, sha, fsutil.file_size(src),
                               self._decide(plan, lid, dst, sha, on_conflict))
                    )
            if entry["history_missing"]:
                plan.issues.append(
                    Issue(
                        "missing-history",
                        "The bundle has no history for this conversation; only metadata would be imported.",
                        not allow_missing_history,
                        lid,
                    )
                )
        return plan

    # ------------------------------------------------------------------ execution
    def execute(self, plan: MigrationPlan, *, dry_run: bool = False) -> list[Check]:
        if plan.blocking_issues:
            raise PlanBlockedError(
                "The plan has blocking issues; nothing was changed:\n  "
                + "\n  ".join(i.message for i in plan.blocking_issues)
            )
        if dry_run:
            plan.status = "dry-run"
            return []
        self.ensure_desktop_closed()
        for src, sha in plan.source_hashes.items():
            if not fsutil.is_file(Path(src)) or fsutil.sha256_file(Path(src)) != sha:
                raise TransferError(f"{src} changed since the plan was made; plan again.")

        plan.status = "in-progress"
        plan.event("started")
        self.store.save_transfer(plan)
        to_backup = [op.dst for op in plan.writes if op.action == OVERWRITE]
        to_backup += [op.src for op in plan.ops if op.kind == "metadata" and plan.mode == "local"]
        try:
            plan.backup_id = self.backups.create(to_backup, f"before transfer {plan.id}")
        except Exception as exc:
            plan.status = "failed"
            plan.error = f"backup failed: {type(exc).__name__}: {exc}"
            plan.event("backup failed; nothing written")
            self.store.save_transfer(plan)
            raise TransferError(f"Could not create the backup, so nothing was changed: {exc}") from exc
        plan.event(f"backup {plan.backup_id}")
        self.store.save_transfer(plan)

        try:
            for op in plan.writes:
                op.state = "writing"
                self.store.save_transfer(plan)
                op.written_sha256 = fsutil.copy_atomic(op.src, op.dst, op.sha256)
                op.state = "written"
                self.store.save_transfer(plan)
        except BaseException as exc:
            plan.error = f"{type(exc).__name__}: {exc}"
            try:
                self._rollback(plan, force=False)
                plan.status = "rolled-back"
                plan.event("failed; rolled back automatically")
            except Exception as rb:  # noqa: BLE001
                plan.status = "interrupted"
                plan.error += f" | rollback failed: {rb}"
                plan.event("failed; automatic rollback incomplete - run undo")
            self.store.save_transfer(plan)
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                raise
            raise TransferError(f"Transfer failed and was rolled back: {plan.error}") from exc

        plan.event("files written")
        checks = self.verify(plan, persist=False)
        plan.status = "verification-failed" if any(c.level == "fail" for c in checks) else FILES_VERIFIED
        plan.event(f"verified: {plan.status}")
        self.store.save_transfer(plan)
        if plan.mode == "import" and plan.staging and plan.status == FILES_VERIFIED:
            fsutil.rmtree(Path(plan.staging))
        return checks

    # ------------------------------------------------------------------ verification
    def verify(self, plan: MigrationPlan, *, persist: bool = True) -> list[Check]:
        checks: list[Check] = []
        undone = plan.status in ("rolled-back", "undone")
        for op in plan.ops:
            subj = f"{op.session} {op.kind} {op.dst.name}"
            if op.state == "written":
                if not fsutil.is_file(op.dst):
                    checks.append(Check("fail", subj, f"missing at destination {op.dst}"))
                elif fsutil.sha256_file(op.dst) == op.written_sha256:
                    checks.append(Check("ok", subj, "SHA-256 matches the source"))
                else:
                    checks.append(Check("warn", subj, "changed since the transfer (normal once Claude Desktop opened it)"))
            elif op.state == "writing":
                checks.append(Check("fail", subj, "interrupted while writing; run `sessionbridge undo`"))
            elif op.action == SKIP_IDENTICAL and not undone:
                level = "ok" if fsutil.is_file(op.dst) else "fail"
                checks.append(Check(level, subj, "already present in destination"))

        if plan.mode == "local":
            for src, sha in plan.source_hashes.items():
                if not fsutil.is_file(Path(src)):
                    checks.append(Check("fail", f"original {Path(src).name}", "ORIGINAL IS MISSING"))
                elif fsutil.sha256_file(Path(src)) == sha:
                    checks.append(Check("ok", f"original {Path(src).name}", "original intact"))
                else:
                    checks.append(Check("warn", f"original {Path(src).name}", "original present but modified since (Desktop activity)"))

        if not undone:
            for sess in plan.sessions:
                lid = sess["local_id"]
                meta = next((o for o in plan.ops if o.session == lid and o.kind == "metadata"), None)
                if meta is None:
                    continue
                if meta.action == SKIP_CONFLICT:
                    plan.session_status[lid] = SKIPPED
                    continue
                if plan.session_status.get(lid) == CONFIRMED:
                    continue
                missing = [p for p in sess["history_paths"] if not fsutil.is_file(Path(p))]
                if not fsutil.is_file(meta.dst):
                    plan.session_status[lid] = FAILED
                elif missing or sess["history_missing"]:
                    plan.session_status[lid] = METADATA_ONLY
                    checks.append(Check("warn" if not missing else "fail", lid,
                                        "metadata only - history not present: NOT a complete migration"))
                else:
                    plan.session_status[lid] = FILES_VERIFIED
                    checks.append(Check("ok", lid, "history present"))
        if persist:
            self.store.save_transfer(plan)
        return checks

    # ------------------------------------------------------------------ undo
    def undo(self, plan: MigrationPlan, *, force: bool = False) -> None:
        if plan.status in ("undone", "rolled-back"):
            raise TransferError(f"Transfer {plan.id} is already {plan.status}.")
        if plan.status in ("planned", "dry-run"):
            raise TransferError(f"Transfer {plan.id} was never executed.")
        self.ensure_desktop_closed()
        self._rollback(plan, force=force)
        plan.status = "undone"
        plan.event("undone" + (" (forced)" if force else ""))
        self.store.save_transfer(plan)

    def _rollback(self, plan: MigrationPlan, *, force: bool) -> None:
        todo: list[tuple[FileOp, str, dict[str, Any] | None]] = []
        conflicts: list[str] = []
        modified: list[Path] = []
        for op in reversed(plan.ops):
            if op.state not in ("writing", "written"):
                continue
            tmp = fsutil.tmp_path_for(op.dst)
            if fsutil.exists(tmp):
                fsutil.remove(tmp)
            cur = fsutil.sha256_file(op.dst) if fsutil.is_file(op.dst) else None
            ours = cur is not None and cur in (op.sha256, op.written_sha256)
            if op.action == COPY:
                if cur is None:
                    todo.append((op, "none", None))
                elif ours or force:
                    todo.append((op, "delete", None))
                    if not ours:
                        modified.append(op.dst)
                else:
                    conflicts.append(str(op.dst))
            else:  # OVERWRITE
                entry = self.backups.entry_for(plan.backup_id, op.dst) if plan.backup_id else None
                if entry is None:
                    raise TransferError(f"No backup of {op.dst} in transfer {plan.id}; cannot undo it.")
                if cur == entry["sha256"]:
                    todo.append((op, "none", None))
                elif ours or force or cur is None:
                    todo.append((op, "restore", entry))
                    if cur is not None and not ours:
                        modified.append(op.dst)
                else:
                    conflicts.append(str(op.dst))
        if conflicts:
            raise UndoConflictError(conflicts)
        if modified:
            plan.event("backup before undo " + self.backups.create(modified, f"before undo of {plan.id}"))
        for op, action, entry in todo:
            if action == "delete":
                fsutil.remove(op.dst)
            elif action == "restore" and entry is not None and plan.backup_id:
                self.backups.restore_entry(plan.backup_id, entry)
            op.state = "rolled-back"
            self.store.save_transfer(plan)

    # ------------------------------------------------------------------ confirmation
    def confirm(self, plan: MigrationPlan, local_ids: list[str] | None) -> None:
        """Record that the user saw the conversation open in Claude Desktop (criterion of done)."""
        if plan.status not in (FILES_VERIFIED, "completed"):
            raise TransferError(f"Transfer {plan.id} is '{plan.status}'; only verified transfers can be confirmed.")
        self.verify(plan, persist=False)
        targets = local_ids or [s for s, st in plan.session_status.items() if st in (FILES_VERIFIED, CONFIRMED)]
        for lid in targets:
            match = [s for s in plan.session_status if s == lid or s.startswith(lid) or s.startswith(f"local_{lid}")]
            if len(match) != 1:
                raise TransferError(f"'{lid}' does not identify one session of transfer {plan.id}.")
            st = plan.session_status[match[0]]
            if st not in (FILES_VERIFIED, CONFIRMED):
                raise TransferError(f"{match[0]} is '{st}' and cannot be confirmed as migrated.")
            plan.session_status[match[0]] = CONFIRMED
        if plan.session_status and all(st in (CONFIRMED, SKIPPED) for st in plan.session_status.values()):
            plan.status = "completed"
        plan.event("confirmed in Claude Desktop: " + ", ".join(targets))
        self.store.save_transfer(plan)
