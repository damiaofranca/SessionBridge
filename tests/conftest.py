"""A synthetic, fully local replica of the Claude Desktop + Claude Code layout.

Mirrors what was observed on real installs:
  <desktop root>/claude-code-sessions/<accountUuid>/<orgUuid>/local_<id>.json
  <claude home>/projects/<encoded cwd>/<cliSessionId>.jsonl  (+ <cliSessionId>/ artifacts)
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest

from sessionbridge.app import SessionBridge
from sessionbridge.parser import encode_project_dir
from sessionbridge.platforms.base import PlatformAdapter

PERSONAL = ("11111111-1111-4111-8111-111111111111", "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
WORK = ("22222222-2222-4222-8222-222222222222", "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
WORK_ORG2 = ("22222222-2222-4222-8222-222222222222", "cccccccc-cccc-4ccc-8ccc-cccccccccccc")


def sel(pair: tuple[str, str]) -> str:
    return f"{pair[0][:8]}/{pair[1][:8]}"


class FakeClaude:
    def __init__(self, base: Path):
        self.base = base
        self.root = base / "desktop" / "Claude"
        self.home = base / "home" / ".claude"
        self.state = base / "state"
        self.running: list[str] = []
        for acct, org in (PERSONAL, WORK, WORK_ORG2):
            self.org_dir((acct, org)).mkdir(parents=True, exist_ok=True)
        # noise that discovery must ignore
        (self.root / "claude-code-sessions" / "skills-plugin" / PERSONAL[1]).mkdir(parents=True)
        (self.home / "projects").mkdir(parents=True, exist_ok=True)

    def org_dir(self, pair: tuple[str, str]) -> Path:
        return self.root / "claude-code-sessions" / pair[0] / pair[1]

    def add_session(
        self,
        pair: tuple[str, str],
        title: str = "A conversation",
        *,
        cwd: str = "/work/my_project",
        history: bool = True,
        artifacts: bool = True,
        extra: dict | None = None,
    ) -> tuple[str, str]:
        local_id = f"local_{uuid.uuid4()}"
        cli = str(uuid.uuid4())
        meta = {
            "sessionId": local_id,
            "cliSessionId": cli,
            "cwd": cwd,
            "originCwd": cwd,
            "title": title,
            "createdAt": 1764000000000,
            "lastActivityAt": 1764000100000,
            "isArchived": False,
            "lastAssistantCliSessionId": cli,
            "connectorKeyHolders": {},
            **(extra or {}),
        }
        (self.org_dir(pair) / f"{local_id}.json").write_text(json.dumps(meta), encoding="utf-8")
        if history:
            proj = self.home / "projects" / encode_project_dir(cwd)
            proj.mkdir(parents=True, exist_ok=True)
            lines = [{"type": "user", "sessionId": cli, "message": "hi"}, {"type": "assistant", "sessionId": cli}]
            (proj / f"{cli}.jsonl").write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")
            if artifacts:
                art = proj / cli / "tool-results"
                art.mkdir(parents=True)
                (art / "result-1.txt").write_text("tool output", encoding="utf-8")
        return local_id, cli

    def metadata(self, pair: tuple[str, str], local_id: str) -> Path:
        return self.org_dir(pair) / f"{local_id}.json"

    def bridge(self) -> SessionBridge:
        return SessionBridge(
            adapter=PlatformAdapter(env={}, home=self.base / "home"),
            desktop_roots=[self.root],
            claude_home=self.home,
            state_dir=self.state,
            desktop_checker=lambda: list(self.running),
        )


@pytest.fixture
def fake(tmp_path: Path) -> FakeClaude:
    return FakeClaude(tmp_path)
