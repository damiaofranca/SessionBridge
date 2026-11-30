"""Credential guard: SessionBridge never transfers tokens, keys or other secrets.

Metadata is scanned before every transfer/export. Anything that looks like a credential
blocks the operation (the value itself is never printed).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_SECRET_VALUE_RE = re.compile(
    r"(sk-ant-[A-Za-z0-9_-]{8,}"
    r"|\bBearer\s+[A-Za-z0-9._~+/=-]{16,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\bAKIA[0-9A-Z]{16}\b"
    r"|\bxox[abprs]-[A-Za-z0-9-]{10,})"
)
_SECRET_KEY_SUFFIXES = (
    "accesstoken",
    "refreshtoken",
    "idtoken",
    "sessiontoken",
    "bearertoken",
    "authtoken",
    "apikey",
    "secret",
    "clientsecret",
    "password",
    "passwd",
    "authorization",
    "cookie",
    "credentials",
)


@dataclass(frozen=True)
class Finding:
    path: str
    reason: str


def _norm(key: str) -> str:
    return re.sub(r"[^a-z0-9]", "", key.lower())


def scan_for_credentials(obj: Any, path: str = "$") -> list[Finding]:
    findings: list[Finding] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            if (
                isinstance(k, str)
                and _norm(k).endswith(_SECRET_KEY_SUFFIXES)
                and isinstance(v, str)
                and len(v) >= 8
            ):
                findings.append(Finding(p, "credential-like key"))
            else:
                findings.extend(scan_for_credentials(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            findings.extend(scan_for_credentials(v, f"{path}[{i}]"))
    elif isinstance(obj, str) and _SECRET_VALUE_RE.search(obj):
        findings.append(Finding(path, "value looks like an API key or token"))
    return findings
