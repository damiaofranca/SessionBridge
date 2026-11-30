from __future__ import annotations

import pytest
from conftest import PERSONAL, WORK, sel
from typer.testing import CliRunner

from sessionbridge import cli

runner = CliRunner()


@pytest.fixture
def run(fake, monkeypatch):
    monkeypatch.setattr(cli, "make_bridge", lambda **kw: fake.bridge())

    def _run(*args):
        return runner.invoke(cli.app, list(args))

    return _run


def test_full_cli_flow(fake, run):
    lid, _ = fake.add_session(PERSONAL, "CLI flow")
    r = run("scan")
    assert r.exit_code == 0 and sel(PERSONAL) in r.output

    r = run("list", sel(PERSONAL))
    assert "CLI flow" in r.output

    r = run("plan", "--from", sel(PERSONAL), "--to", sel(WORK), lid)
    assert r.exit_code == 0 and not fake.metadata(WORK, lid).exists()

    r = run("migrate", "--from", sel(PERSONAL), "--to", sel(WORK), lid, "--dry-run")
    assert r.exit_code == 0 and "Dry run" in r.output and not fake.metadata(WORK, lid).exists()

    r = run("migrate", "--from", sel(PERSONAL), "--to", sel(WORK), lid, "--yes")
    assert r.exit_code == 0, r.output
    assert "NOT complete yet" in r.output and fake.metadata(WORK, lid).exists()
    tid = fake.bridge().transfers()[0].id

    assert run("verify", tid).exit_code == 0
    assert run("log").exit_code == 0
    r = run("confirm", tid)
    assert r.exit_code == 0 and "confirmed" in r.output

    r = run("undo", tid, "--yes")
    assert r.exit_code == 0 and not fake.metadata(WORK, lid).exists()


def test_migrate_requires_confirmation(fake, run):
    lid, _ = fake.add_session(PERSONAL)
    r = runner.invoke(cli.app, ["migrate", "--from", sel(PERSONAL), "--to", sel(WORK), lid], input="n\n")
    assert r.exit_code == 1 and not fake.metadata(WORK, lid).exists()


def test_blocked_plan_exits_2(fake, run):
    lid, _ = fake.add_session(PERSONAL, history=False)
    r = run("migrate", "--from", sel(PERSONAL), "--to", sel(WORK), lid, "--yes")
    assert r.exit_code == 2 and not fake.metadata(WORK, lid).exists()


def test_desktop_running_is_a_clean_error(fake, run):
    lid, _ = fake.add_session(PERSONAL)
    fake.running = ["Claude.exe (pid 1)"]
    r = run("migrate", "--from", sel(PERSONAL), "--to", sel(WORK), lid, "--yes")
    assert r.exit_code == 1 and "Claude Desktop is running" in r.output


def test_backup_restore_cli(fake, run):
    fake.add_session(PERSONAL)
    r = run("backup", sel(PERSONAL))
    assert r.exit_code == 0
    assert run("restore").exit_code == 0
