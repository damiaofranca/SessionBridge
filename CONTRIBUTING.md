# Contributing

Thanks for helping. Bug reports from real Claude Desktop installs are the most valuable
contribution, because Claude's file layout differs between systems and versions.

## Reporting a problem

Open an [issue](https://github.com/damiaofranca/SessionBridge/issues/new/choose) and include
your system, Claude Desktop version and the command you ran. **Never paste conversation
content, account e-mails or full account IDs**; the first 8 characters are enough.

## Working on the code

Requires Python 3.10+.

```
git clone https://github.com/damiaofranca/SessionBridge
cd SessionBridge
python -m venv .venv
.venv/bin/pip install -e ".[dev]"      # Windows: .venv\Scripts\pip install -e ".[dev]"
pytest
```

Tests use a synthetic copy of Claude's folders and never touch your real data.

Guidelines:

- Keep the safety guarantees in the README: never modify originals, never overwrite
  silently, back up before writing, verify hashes.
- Add a test for every bug fix and every new scenario.
- Logic goes in `app` and below; `cli` only parses arguments and prints.
- Update `CHANGELOG.md` under an "Unreleased" heading.

## Releasing

1. Move the "Unreleased" notes in `CHANGELOG.md` to the new version and bump `version` in
   `pyproject.toml` and `src/sessionbridge/__init__.py`.
2. Commit, then tag and push: `git tag v0.2.0 && git push origin v0.2.0`.
3. The Release workflow builds the executables and publishes the GitHub release.
