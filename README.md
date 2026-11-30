# SessionBridge

Move Claude Desktop / Claude Code conversations between accounts and organizations,
in any direction (personal → work, work → personal, org → org), on Linux, Windows and macOS.

> **Unofficial tool.** It works on Claude's local, undocumented file layout, which can
> change with any Claude release. Conversations can contain data that belongs to an
> organization: moving them may be governed by your organization's policies. Only move
> data you are allowed to move.

## How it works

Claude Desktop keeps a small index file per conversation, per account and organization:

```
<desktop data>/claude-code-sessions/<accountUuid>/<orgUuid>/local_<id>.json
```

The transcript itself lives in Claude Code's folder, shared by all accounts on a computer:

```
~/.claude/projects/<encoded working dir>/<cliSessionId>.jsonl   (+ <cliSessionId>/ artifacts)
```

On the **same computer**, copying the `local_<id>.json` file unchanged into the destination
account's folder is enough for the conversation to show up there (validated manually on Ubuntu).
Both accounts then read the same transcript: nothing is duplicated, the original stays where it
is, and new messages sent from either account go to that shared file.

Between **computers**, `export` packs the index file, the transcript and its artifacts into a
bundle and `import` puts them in place on the other machine.

### Where the Desktop data is found

| OS | Candidates (only folders that contain `claude-code-sessions` are used) |
|----|----|
| Linux | `$XDG_CONFIG_HOME/Claude` (`~/.config/Claude`), `Claude-3p`, `claude-desktop`, Flatpak `~/.var/app/*/config/Claude` |
| macOS | `~/Library/Application Support/Claude`, `Claude-3p` |
| Windows | `%LOCALAPPDATA%\Claude-Data\claude_<package>` (Store/MSIX build), `%LOCALAPPDATA%\Claude-3p`, `%APPDATA%\Claude`, packaged `LocalCache` folders |

Override with `--desktop-root PATH` (repeatable) or `SESSIONBRIDGE_DESKTOP_ROOTS`.
Claude Code's folder is `$CLAUDE_CONFIG_DIR` or `~/.claude`; override with `--claude-home`.

## Install

```
pipx install sessionbridge        # or: pip install sessionbridge
```

From source: `pip install -e ".[dev]"`.

## Usage

Quit Claude Desktop completely first. SessionBridge refuses to write while it is running.

```
sessionbridge scan                                   # installations, accounts, orgs, counts
sessionbridge list 1a2b3c4d/5e6f7a8b                 # conversations of one account/org
sessionbridge plan    --from 1a2b3c4d/5e6f7a8b --to 9c8d7e6f/00000000 0f3a12   # changes nothing
sessionbridge migrate --from 1a2b3c4d/5e6f7a8b --to 9c8d7e6f/00000000 0f3a12 9b77c0
sessionbridge migrate --from 1a2b3c4d --to 9c8d7e6f --all --dry-run
sessionbridge verify  <transfer id>
sessionbridge confirm <transfer id>                  # after checking it in Claude Desktop
sessionbridge undo    <transfer id>
sessionbridge backup  1a2b3c4d/5e6f7a8b --with-history
sessionbridge restore                                # list backups
sessionbridge restore <backup id>
sessionbridge export  --from 1a2b3c4d/5e6f7a8b 0f3a12 --out move.zip
sessionbridge import  move.zip --to 9c8d7e6f/00000000
sessionbridge log                                    # past transfers
```

Selectors are `<account>/<organization>` UUID prefixes (shown by `scan`); an account prefix
alone works when it has one organization. Sessions are picked by id prefix (`local_` optional)
or Claude Code session id prefix, or `--all`.

## Safety guarantees

- **Originals are never modified or deleted.** Only destination files are written.
- **No silent overwrite.** A different file already in the destination blocks the plan unless
  `--on-conflict skip` or `--on-conflict overwrite` (which backs the file up first). Identical
  files are reported as duplicates and skipped.
- **Plan, confirm, then write.** `plan` and `--dry-run` change nothing; `migrate` shows the plan,
  a data-policy notice, and asks for confirmation (`--yes` to skip the prompt).
- **Backups** of every file that is overwritten (and a snapshot of the source index files) are
  taken before writing, with SHA-256 per file.
- **Journal + atomic writes.** Each file is written to a temp file, hash-checked and renamed.
  The transfer manifest records every step, so a failure rolls back automatically and a killed
  process can be cleaned up with `undo`.
- **Integrity.** SHA-256 of every file is recorded in the manifest and re-checked by `verify`.
- **No credentials.** Metadata that looks like it contains tokens or keys blocks the transfer.
  Only conversation files are ever read; auth files are never touched.
- **Honest status.** A transfer is `files-verified` when the files are in place and verified,
  `metadata-only` when the history is missing (never reported as migrated), and `completed`
  only after you `confirm` that the conversation appears and opens in Claude Desktop.

State (manifests, backups) lives in `%LOCALAPPDATA%\SessionBridge`,
`~/Library/Application Support/SessionBridge` or `~/.local/share/sessionbridge`
(override: `--state-dir` / `SESSIONBRIDGE_HOME`).

## Status of validation

| Scenario | Status |
|----|----|
| Same computer, metadata copied unchanged (Ubuntu) | validated manually by the author of the spec |
| Same computer on Windows / macOS | covered by automated tests on synthetic data; needs the manual reference test |
| Between computers (`export`/`import`) | covered by automated tests; **not yet validated with a real Claude Desktop** |

The manual reference test is in [docs/REFERENCE_TEST.md](docs/REFERENCE_TEST.md).

## Development

```
pip install -e ".[dev]"
pytest
```

Layers: `cli` (Typer/Rich) → `app` (orchestration) → `discovery`, `parser`, `migration`,
`backup`, `bundle`, `security`, `fsutil` (long-path safe IO + hashing) → `platforms`
(Linux / Windows / macOS adapters). A GUI can use `sessionbridge.app.SessionBridge` directly.

## License

MIT
