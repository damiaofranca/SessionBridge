# SessionBridge

[![CI](https://github.com/damiaofranca/SessionBridge/actions/workflows/ci.yml/badge.svg)](https://github.com/damiaofranca/SessionBridge/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/damiaofranca/SessionBridge)](https://github.com/damiaofranca/SessionBridge/releases/latest)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**Move your Claude Desktop conversations from one account to another.**

Signed in to Claude Desktop with a personal account and a work account? SessionBridge
copies Claude Code conversations between them, in either direction, so they show up in the
other account's sidebar. Your original conversations are never changed or deleted.

- Personal → work, work → personal, or between any two organizations
- One conversation, several, or all of them
- Same computer, or to another computer
- Windows, macOS and Linux, single executable, nothing to install

> [!IMPORTANT]
> SessionBridge is an unofficial tool. It works with files Claude Desktop keeps on your
> computer, and a Claude update can change them. Work conversations may belong to your
> employer: only move them if your organization allows it.

## Download and install

Download the file for your system, then run its `install` command once. It copies itself to
a folder in your user profile and adds that folder to your PATH, so `sessionbridge` works in
any terminal. No administrator rights, no Python, nothing else to install.

| System | File |
|---|---|
| Windows (x64) | [sessionbridge-windows-x64.exe](https://github.com/damiaofranca/SessionBridge/releases/latest/download/sessionbridge-windows-x64.exe) |
| macOS (Apple Silicon) | [sessionbridge-macos-arm64](https://github.com/damiaofranca/SessionBridge/releases/latest/download/sessionbridge-macos-arm64) |
| Linux (x64) | [sessionbridge-linux-x64](https://github.com/damiaofranca/SessionBridge/releases/latest/download/sessionbridge-linux-x64) |

**Windows.** Double-click the downloaded file and answer `Y`. Or, in PowerShell:

```powershell
& "$HOME\Downloads\sessionbridge-windows-x64.exe" install
```

If SmartScreen warns about the file, click *More info* → *Run anyway* (the executable is not
code-signed yet).

**macOS**, in Terminal:

```sh
cd ~/Downloads
chmod +x sessionbridge-macos-arm64
xattr -d com.apple.quarantine sessionbridge-macos-arm64
./sessionbridge-macos-arm64 install
```

**Linux:**

```sh
cd ~/Downloads
chmod +x sessionbridge-linux-x64
./sessionbridge-linux-x64 install
```

Then **open a new terminal window** (the old one does not see the new PATH) and check:

```
sessionbridge --version
```

To remove it later: `sessionbridge uninstall`. Checksums for every file are in `SHA256SUMS.txt`
on the [releases page](https://github.com/damiaofranca/SessionBridge/releases).

## Move a conversation in 4 steps

**1. Quit Claude Desktop completely**, including the icon in the system tray or menu bar.
SessionBridge refuses to change anything while it is running.

**2. Find your accounts.**

```
sessionbridge scan
```

Each account and organization gets a short **selector** such as `1a2b3c4d/5e6f7a8b`.
To see the conversations of one of them:

```
sessionbridge list 1a2b3c4d/5e6f7a8b
```

**3. Move the conversation.** Pass the source (`--from`), the destination (`--to`) and the
first characters of the conversation id shown by `list`:

```
sessionbridge migrate --from 1a2b3c4d/5e6f7a8b --to 9c8d7e6f/00000000 0f3a12
```

SessionBridge shows what it will do and asks before writing anything. Use `--all` instead of
an id to move every conversation, or `--dry-run` to only preview.

**4. Check it in Claude Desktop.** Open Claude Desktop with the destination account. Once the
conversation appears and opens, mark the transfer as done with the id SessionBridge printed:

```
sessionbridge confirm 20261130-153012-ab12cd
```

## Move to another computer

On the first computer, pack the conversations into one file:

```
sessionbridge export --from 1a2b3c4d/5e6f7a8b 0f3a12 --out conversations.zip
```

Copy `conversations.zip` to the other computer, quit Claude Desktop there, then:

```
sessionbridge import conversations.zip --to 9c8d7e6f/00000000
```

The file contains full transcripts. Keep it somewhere safe and delete it when you are done.

## Undo and backups

| To... | Run |
|---|---|
| Undo a transfer (removes the copy, never the original) | `sessionbridge undo <transfer id>` |
| See past transfers | `sessionbridge log` |
| Check a transfer again | `sessionbridge verify <transfer id>` |
| Back up an account's conversations | `sessionbridge backup <selector> --with-history` |
| List or restore backups | `sessionbridge restore` / `sessionbridge restore <backup id>` |

## Good to know

- **On the same computer, both accounts share one transcript.** The conversation is not
  duplicated: the destination account points at the same history file. New messages sent
  from either account are added to it.
- **Some conversations can't be moved.** If a conversation's history file no longer exists on
  the computer, SessionBridge stops and says so instead of copying an empty shell.
- **Nothing is overwritten silently.** If the destination already has a different version of
  a conversation, the transfer stops. Add `--on-conflict skip` to leave it, or
  `--on-conflict overwrite` to replace it (a backup is taken first).
- **Every change is backed up and checked.** Files are copied with a SHA-256 check, a failed
  transfer is rolled back automatically, and every transfer can be undone.
- **Credentials are never copied.** A conversation whose settings look like they contain a
  token or key is refused.

## All commands

| Command | What it does |
|---|---|
| `scan` | Lists accounts, organizations and how many conversations each has |
| `list <selector>` | Lists the conversations of one account/organization |
| `plan --from … --to … <ids>` | Previews a transfer without changing anything |
| `migrate --from … --to … <ids>` | Moves conversations on this computer |
| `confirm <transfer>` | Marks a transfer as done after checking it in Claude Desktop |
| `verify <transfer>` | Checks the copies and the originals again |
| `undo <transfer>` | Reverts a transfer |
| `export` / `import` | Moves conversations to another computer |
| `backup` / `restore` | Backs up and restores an account's conversations |
| `log` | Lists past transfers |
| `install` / `uninstall` | Puts `sessionbridge` on your PATH / removes it |

Run `sessionbridge <command> --help` for every option.

<details>
<summary>Where SessionBridge looks for Claude's files</summary>

Claude Desktop keeps one small file per conversation for each account and organization:

```
<Claude Desktop folder>/claude-code-sessions/<account>/<organization>/local_<id>.json
```

The conversation itself is in Claude Code's folder, shared by all accounts on the computer:

```
~/.claude/projects/<project folder>/<session id>.jsonl
```

| System | Claude Desktop folders searched |
|---|---|
| Windows | `%LOCALAPPDATA%\Claude-Data\claude_*`, `%LOCALAPPDATA%\Claude-3p`, `%APPDATA%\Claude` |
| macOS | `~/Library/Application Support/Claude`, `~/Library/Application Support/Claude-3p` |
| Linux | `~/.config/Claude`, `~/.config/Claude-3p`, Flatpak `~/.var/app/*/config/Claude` |

If yours is elsewhere, use `--desktop-root <folder>`. For Claude Code's folder, use
`--claude-home <folder>` (default: `$CLAUDE_CONFIG_DIR` or `~/.claude`).

SessionBridge keeps its own transfer records and backups in `%LOCALAPPDATA%\SessionBridge`,
`~/Library/Application Support/SessionBridge` or `~/.local/share/sessionbridge`.

</details>

## Testing status

Automated tests run on Windows, macOS and Linux on every change. Copying a conversation
between two accounts on the same computer was confirmed by hand on Ubuntu. Moving
conversations between computers is covered by the automated tests but has not yet been
confirmed with a real Claude Desktop. The manual check is described in
[docs/REFERENCE_TEST.md](docs/REFERENCE_TEST.md).

## Development

Requires Python 3.10+.

```
pip install -e ".[dev]"
pytest
```

Build the executable for your system with `pip install -e ".[build]"` and
`python packaging/build.py`. Pushing a `v*` tag builds the executables for all three systems
and publishes them as a GitHub release.

Code layout: `cli` (commands and output) → `app` (orchestration) → `discovery`, `parser`,
`migration`, `backup`, `bundle`, `security` → `platforms` (Windows, macOS and Linux paths).
A graphical interface can reuse `sessionbridge.app.SessionBridge`.

## Contributing

Bug reports from real installs help the most. See [CONTRIBUTING.md](CONTRIBUTING.md), and
report security problems privately as described in [SECURITY.md](SECURITY.md). Changes are
listed in [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE)
