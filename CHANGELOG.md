# Changelog

All notable changes to SessionBridge are listed here. Versions follow
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-11-30

First release.

### Added

- Standalone executables for Windows (x64), macOS (Apple Silicon) and Linux (x64).
- `scan` and `list` to find accounts, organizations and conversations.
- `plan` and `migrate` to move conversations between any two accounts or organizations
  on the same computer, with `--dry-run`, `--all` and `--on-conflict skip|overwrite`.
- `export` and `import` to move conversations to another computer.
- `verify`, `confirm`, `undo` and `log` to check, complete and revert transfers.
- `backup` and `restore` for an account's conversations.
- Safety: originals are never modified, backups before every change, SHA-256 checks,
  automatic rollback on failure, refusal while Claude Desktop is running, credential guard.

### Known limitations

- Moving conversations between computers has not yet been confirmed with a real
  Claude Desktop.
- No build for Intel Macs yet; use `pip install` from source there.
- Executables are not code-signed.

[0.1.0]: https://github.com/damiaofranca/SessionBridge/releases/tag/v0.1.0
