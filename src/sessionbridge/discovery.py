"""Discovery layer: data roots -> accounts -> organizations -> metadata files."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from pathlib import Path

from . import fsutil
from .models import Account, DataRoot, Organization

UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE
)
METADATA_RE = re.compile(r"^local_[A-Za-z0-9][A-Za-z0-9-]*\.json$")


def find_data_roots(candidates: Iterable[Path]) -> list[DataRoot]:
    """Keep the candidates that contain ``claude-code-sessions``, de-duplicated."""
    seen: set[str] = set()
    roots: list[DataRoot] = []
    for c in candidates:
        c = Path(c)
        try:
            if not fsutil.is_dir(DataRoot(c).sessions_dir):
                continue
            key = os.path.normcase(os.path.realpath(c))
        except OSError:
            continue
        if key not in seen:
            seen.add(key)
            roots.append(DataRoot(c))
    return roots


def find_accounts(root: DataRoot) -> list[Account]:
    # Non-UUID folders (e.g. "skills-plugin") are not accounts.
    return [
        Account(d.name, root)
        for d in fsutil.child_dirs(root.sessions_dir)
        if UUID_RE.match(d.name)
    ]


def find_organizations(account: Account) -> list[Organization]:
    return [
        Organization(d.name, account)
        for d in fsutil.child_dirs(account.dir)
        if UUID_RE.match(d.name)
    ]


def metadata_files(org: Organization) -> list[Path]:
    return [p for p in fsutil.child_files(org.dir) if METADATA_RE.match(p.name)]
