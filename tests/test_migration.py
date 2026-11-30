"""Transfer scenarios required by the spec (section 10)."""

from __future__ import annotations

import json

import pytest
from conftest import PERSONAL, WORK, WORK_ORG2, sel

from sessionbridge import fsutil, migration
from sessionbridge.errors import (
    DesktopRunningError,
    PlanBlockedError,
    TransferError,
    UndoConflictError,
)
from sessionbridge.models import CONFIRMED, FILES_VERIFIED, METADATA_ONLY


def sha(p):
    return fsutil.sha256_file(p)


def transfer(fake, src, dst, ids=None, all_=False, **kw):
    b = fake.bridge()
    plan = b.plan_transfer(sel(src), sel(dst), ids, all_, **kw)
    checks = b.migrate(plan)
    return b, plan, checks


@pytest.mark.parametrize("src,dst", [(PERSONAL, WORK), (WORK, PERSONAL), (WORK, WORK_ORG2)],
                         ids=["personal->work", "work->personal", "between-orgs"])
def test_transfer_copies_metadata_unchanged_and_keeps_original(fake, src, dst):
    lid, cli = fake.add_session(src, "Spec review")
    original = fake.metadata(src, lid)
    before = sha(original)

    b, plan, checks = transfer(fake, src, dst, [lid])

    copied = fake.metadata(dst, lid)
    assert copied.read_bytes() == original.read_bytes()  # content unchanged (validated on Ubuntu)
    assert sha(original) == before  # original untouched
    assert plan.status == FILES_VERIFIED
    assert plan.session_status[lid] == FILES_VERIFIED
    assert not [c for c in checks if c.level == "fail"]
    # the destination account now sees it, with the shared history
    [s] = b.sessions(b.resolve_org(sel(dst)))
    assert s.local_id == lid and s.history_complete
    assert any(i.kind == "shared-history" for i in plan.issues)


def test_transfer_several_and_all(fake):
    ids = [fake.add_session(PERSONAL, f"c{i}")[0] for i in range(3)]
    _, plan, _ = transfer(fake, PERSONAL, WORK, ids[:2])
    assert {o.session for o in plan.writes} == set(ids[:2])
    _, plan2, _ = transfer(fake, PERSONAL, WORK, all_=True)
    assert [o.action for o in plan2.ops].count("skip-identical") == 2
    assert all(fake.metadata(WORK, i).exists() for i in ids)


def test_duplicate_identical_is_skipped(fake):
    lid, _ = fake.add_session(PERSONAL)
    transfer(fake, PERSONAL, WORK, [lid])
    b = fake.bridge()
    plan = b.plan_transfer(sel(PERSONAL), sel(WORK), [lid])
    assert plan.ops[0].action == "skip-identical" and not plan.blocking_issues
    assert not plan.writes


def _make_conflict(fake, lid):
    dst = fake.metadata(WORK, lid)
    data = json.loads(fake.metadata(PERSONAL, lid).read_text())
    data["title"] = "edited in destination"
    dst.write_text(json.dumps(data))
    return dst


def test_conflict_blocks_by_default_and_never_overwrites_silently(fake):
    lid, _ = fake.add_session(PERSONAL)
    dst = _make_conflict(fake, lid)
    before = sha(dst)
    b = fake.bridge()
    plan = b.plan_transfer(sel(PERSONAL), sel(WORK), [lid])
    assert plan.blocking_issues[0].kind == "conflict"
    with pytest.raises(PlanBlockedError):
        b.migrate(plan)
    assert sha(dst) == before


def test_conflict_skip(fake):
    lid, _ = fake.add_session(PERSONAL)
    dst = _make_conflict(fake, lid)
    before = sha(dst)
    _, plan, _ = transfer(fake, PERSONAL, WORK, [lid], on_conflict="skip")
    assert sha(dst) == before
    assert plan.session_status[lid] == "skipped"


def test_conflict_overwrite_backs_up_and_undo_restores(fake):
    lid, _ = fake.add_session(PERSONAL)
    dst = _make_conflict(fake, lid)
    before = sha(dst)
    b, plan, _ = transfer(fake, PERSONAL, WORK, [lid], on_conflict="overwrite")
    assert sha(dst) == sha(fake.metadata(PERSONAL, lid))
    assert b.backups.entry_for(plan.backup_id, dst)["sha256"] == before
    b.undo(plan.id)
    assert sha(dst) == before
    assert fake.metadata(PERSONAL, lid).exists()


def test_missing_history_blocks_unless_allowed_and_is_never_called_complete(fake):
    lid, _ = fake.add_session(PERSONAL, history=False)
    b = fake.bridge()
    plan = b.plan_transfer(sel(PERSONAL), sel(WORK), [lid])
    assert plan.blocking_issues[0].kind == "missing-history"

    b, plan, _ = transfer(fake, PERSONAL, WORK, [lid], allow_missing_history=True)
    assert plan.session_status[lid] == METADATA_ONLY
    with pytest.raises(TransferError, match="metadata-only"):
        b.confirm(plan.id, [lid])


def test_invalid_metadata_blocks(fake):
    (fake.org_dir(PERSONAL) / "local_broken.json").write_text("{nope", encoding="utf-8")
    b = fake.bridge()
    plan = b.plan_transfer(sel(PERSONAL), sel(WORK), ["broken"])
    assert plan.blocking_issues[0].kind == "invalid-metadata"
    assert not (fake.org_dir(WORK) / "local_broken.json").exists()


def test_credentials_are_never_transferred(fake):
    lid, _ = fake.add_session(PERSONAL, extra={"mcp": {"headers": {"Authorization": "Bearer abcdefghijklmnopqrstuvwxyz"}}})
    plan = fake.bridge().plan_transfer(sel(PERSONAL), sel(WORK), [lid])
    assert any(i.kind == "credentials" and i.blocking for i in plan.issues)


def test_same_location_blocked(fake):
    lid, _ = fake.add_session(PERSONAL)
    plan = fake.bridge().plan_transfer(sel(PERSONAL), sel(PERSONAL), [lid])
    assert plan.blocking_issues[0].kind == "same-location"


def test_refuses_while_desktop_runs(fake):
    lid, _ = fake.add_session(PERSONAL)
    fake.running = ["Claude.exe (pid 42)"]
    b = fake.bridge()
    plan = b.plan_transfer(sel(PERSONAL), sel(WORK), [lid])
    with pytest.raises(DesktopRunningError):
        b.migrate(plan)
    assert not fake.metadata(WORK, lid).exists()


def test_dry_run_writes_nothing(fake):
    lid, _ = fake.add_session(PERSONAL)
    b = fake.bridge()
    plan = b.plan_transfer(sel(PERSONAL), sel(WORK), [lid])
    b.migrate(plan, dry_run=True)
    assert not fake.metadata(WORK, lid).exists()
    assert not fake.state.exists()


def test_interruption_rolls_back_automatically(fake, monkeypatch):
    ids = [fake.add_session(PERSONAL, f"c{i}")[0] for i in range(3)]
    real = fsutil.copy_atomic
    calls = {"n": 0}

    def flaky(src, dst, expected=None):
        if fsutil.same_path(dst.parent, fake.org_dir(WORK)):  # only the transfer writes
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("disk unplugged")
        return real(src, dst, expected)

    monkeypatch.setattr(migration.fsutil, "copy_atomic", flaky)
    b = fake.bridge()
    plan = b.plan_transfer(sel(PERSONAL), sel(WORK), ids)
    with pytest.raises(TransferError, match="rolled back"):
        b.migrate(plan)
    assert list(fake.org_dir(WORK).iterdir()) == []
    assert all(fake.metadata(PERSONAL, i).exists() for i in ids)
    assert b.transfer(plan.id).status == "rolled-back"


def test_crash_mid_transfer_can_be_undone(fake):
    """Process killed after one file: the journal says 'writing'; undo cleans up."""
    ids = [fake.add_session(PERSONAL, f"c{i}")[0] for i in range(2)]
    b = fake.bridge()
    plan = b.plan_transfer(sel(PERSONAL), sel(WORK), ids)
    plan.status = "in-progress"
    first, second = plan.writes
    first.written_sha256 = fsutil.copy_atomic(first.src, first.dst, first.sha256)
    first.state = "written"
    second.state = "writing"
    with open(fsutil.lp(fsutil.tmp_path_for(second.dst)), "wb") as f:  # may exceed MAX_PATH
        f.write(b"partial")
    b.store.save_transfer(plan)

    _, checks = b.verify(plan.id)
    assert any(c.level == "fail" and "interrupted" in c.message for c in checks)
    b.undo(plan.id)
    assert list(fake.org_dir(WORK).iterdir()) == []


def test_undo_refuses_when_destination_was_modified_unless_forced(fake):
    lid, _ = fake.add_session(PERSONAL)
    b, plan, _ = transfer(fake, PERSONAL, WORK, [lid])
    dst = fake.metadata(WORK, lid)
    dst.write_text(dst.read_text().replace("A conversation", "Opened in Desktop"))
    with pytest.raises(UndoConflictError):
        b.undo(plan.id)
    assert dst.exists()
    b.undo(plan.id, force=True)
    assert not dst.exists()
    assert fake.metadata(PERSONAL, lid).exists()


def test_backup_failure_changes_nothing(fake, monkeypatch):
    lid, _ = fake.add_session(PERSONAL)
    b = fake.bridge()
    plan = b.plan_transfer(sel(PERSONAL), sel(WORK), [lid])

    def boom(*a, **k):
        raise OSError("backup disk full")

    monkeypatch.setattr(b.backups, "create", boom)
    with pytest.raises(TransferError, match="nothing was changed"):
        b.migrate(plan)
    assert not fake.metadata(WORK, lid).exists()
    assert b.transfer(plan.id).status == "failed"


def test_verify_flags_missing_original_and_destination(fake):
    lid, _ = fake.add_session(PERSONAL)
    b, plan, _ = transfer(fake, PERSONAL, WORK, [lid])
    fake.metadata(WORK, lid).unlink()
    _, checks = b.verify(plan.id)
    assert any(c.level == "fail" and "missing at destination" in c.message for c in checks)


def test_confirm_completes_transfer(fake):
    lid, _ = fake.add_session(PERSONAL)
    b, plan, _ = transfer(fake, PERSONAL, WORK, [lid])
    p = b.confirm(plan.id)
    assert p.session_status[lid] == CONFIRMED and p.status == "completed"
