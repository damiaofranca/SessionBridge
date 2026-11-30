"""Domain entities: Account, Organization, Session, MigrationPlan and friends."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SESSIONS_DIRNAME = "claude-code-sessions"

# FileOp.action values
COPY = "copy"
OVERWRITE = "overwrite"
SKIP_IDENTICAL = "skip-identical"
SKIP_CONFLICT = "skip-conflict"
BLOCKED = "blocked"
WRITE_ACTIONS = (COPY, OVERWRITE)

# Per-session status values (MigrationPlan.session_status)
FILES_VERIFIED = "files-verified"  # files in place + verified; Desktop check still pending
METADATA_ONLY = "metadata-only"  # history missing: NOT a complete migration
SKIPPED = "skipped"
FAILED = "failed"
CONFIRMED = "confirmed"  # user confirmed it opens in Claude Desktop


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass(frozen=True)
class DataRoot:
    """A Claude Desktop data directory: the folder that contains ``claude-code-sessions``."""

    path: Path

    @property
    def sessions_dir(self) -> Path:
        return self.path / SESSIONS_DIRNAME


@dataclass(frozen=True)
class Account:
    uuid: str
    root: DataRoot

    @property
    def dir(self) -> Path:
        return self.root.sessions_dir / self.uuid


@dataclass(frozen=True)
class Organization:
    uuid: str
    account: Account

    @property
    def dir(self) -> Path:
        return self.account.dir / self.uuid

    @property
    def ref(self) -> str:
        return f"{self.account.uuid}/{self.uuid}"

    @property
    def short_ref(self) -> str:
        return f"{self.account.uuid[:8]}/{self.uuid[:8]}"

    def to_dict(self) -> dict[str, str]:
        return {
            "root": str(self.account.root.path),
            "account": self.account.uuid,
            "organization": self.uuid,
        }


@dataclass
class HistoryRef:
    """A Claude Code transcript (``<cliSessionId>.jsonl``) and its sibling artifacts folder."""

    cli_session_id: str
    jsonl: Path | None = None
    artifacts_dir: Path | None = None

    @property
    def found(self) -> bool:
        return self.jsonl is not None


@dataclass
class Session:
    local_id: str
    metadata_path: Path
    organization: Organization
    raw: dict[str, Any] | None = None
    histories: list[HistoryRef] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def _get(self, key: str) -> Any:
        return self.raw.get(key) if isinstance(self.raw, dict) else None

    @property
    def valid(self) -> bool:
        return self.raw is not None and not self.errors

    @property
    def title(self) -> str:
        t = self._get("title")
        return t.strip() if isinstance(t, str) and t.strip() else "(untitled)"

    @property
    def cli_session_id(self) -> str | None:
        v = self._get("cliSessionId")
        return v if isinstance(v, str) else None

    @property
    def cwd(self) -> str | None:
        v = self._get("cwd")
        return v if isinstance(v, str) else None

    @property
    def last_activity_ms(self) -> int | None:
        for key in ("lastActivityAt", "createdAt"):
            v = self._get(key)
            if isinstance(v, (int, float)):
                return int(v)
        return None

    @property
    def archived(self) -> bool:
        return self._get("isArchived") is True

    @property
    def history_complete(self) -> bool:
        return bool(self.histories) and all(h.found for h in self.histories)


@dataclass
class FileOp:
    kind: str  # metadata | history | artifact
    session: str  # local id
    src: Path
    dst: Path
    sha256: str
    size: int
    action: str
    state: str = "planned"  # planned | writing | written | rolled-back
    written_sha256: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["src"], d["dst"] = str(self.src), str(self.dst)
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> FileOp:
        return cls(**{**d, "src": Path(d["src"]), "dst": Path(d["dst"])})


@dataclass
class Issue:
    kind: str
    message: str
    blocking: bool
    session: str | None = None


@dataclass
class Check:
    level: str  # ok | warn | fail
    subject: str
    message: str


@dataclass
class MigrationPlan:
    """A planned transfer. Once executed it doubles as the transfer manifest/journal."""

    id: str
    mode: str  # local | import
    created_at: str
    destination: dict[str, str]
    sessions: list[dict[str, Any]] = field(default_factory=list)
    ops: list[FileOp] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)
    source_hashes: dict[str, str] = field(default_factory=dict)
    status: str = "planned"
    backup_id: str | None = None
    session_status: dict[str, str] = field(default_factory=dict)
    error: str | None = None
    staging: str | None = None
    events: list[dict[str, str]] = field(default_factory=list)

    @property
    def blocking_issues(self) -> list[Issue]:
        return [i for i in self.issues if i.blocking]

    @property
    def writes(self) -> list[FileOp]:
        return [op for op in self.ops if op.action in WRITE_ACTIONS]

    def event(self, what: str) -> None:
        self.events.append({"at": now_iso(), "event": what})

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["ops"] = [op.to_dict() for op in self.ops]
        d["format"] = "sessionbridge-transfer/1"
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> MigrationPlan:
        d = {k: v for k, v in d.items() if k != "format"}
        d["ops"] = [FileOp.from_dict(o) for o in d.get("ops", [])]
        d["issues"] = [Issue(**i) for i in d.get("issues", [])]
        return cls(**d)
