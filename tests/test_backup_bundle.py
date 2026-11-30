from __future__ import annotations

import json
import zipfile

import pytest
from conftest import PERSONAL, WORK, FakeClaude, sel

from sessionbridge import fsutil
from sessionbridge.errors import BundleError, IntegrityError
from sessionbridge.models import FILES_VERIFIED


def test_backup_and_restore(fake):
    lid, _ = fake.add_session(PERSONAL, "original title")
    b = fake.bridge()
    bid = b.backup_org(sel(PERSONAL), with_history=True)
    meta = fake.metadata(PERSONAL, lid)
    good = meta.read_bytes()
    meta.write_text("{corrupted")
    actions, safety = b.restore(bid)
    assert meta.read_bytes() == good
    assert ("replace" in [a for _, a in actions]) and safety
    # the corrupted version was itself backed up before being replaced
    assert b.backups.load(safety)["entries"][0]["original"] == str(meta)


def test_damaged_backup_is_detected(fake):
    fake.add_session(PERSONAL)
    b = fake.bridge()
    bid = b.backup_org(sel(PERSONAL))
    stored = next((fake.state / "backups" / bid / "files").iterdir())
    stored.write_text("tampered")
    with pytest.raises(IntegrityError):
        b.restore(bid)


def test_export_import_between_computers(fake, tmp_path):
    lid, cli = fake.add_session(WORK, "Move me")
    bundle = tmp_path / "out.zip"
    fake.bridge().export(sel(WORK), [lid], False, bundle)

    other = FakeClaude(tmp_path / "other-computer")  # empty ~/.claude, same account ids
    b2 = other.bridge()
    plan = b2.plan_import(bundle, sel(PERSONAL))
    kinds = sorted(o.kind for o in plan.writes)
    assert kinds == ["artifact", "history", "metadata"]
    checks = b2.migrate(plan)
    assert plan.status == FILES_VERIFIED, checks
    [s] = b2.sessions(b2.resolve_org(sel(PERSONAL)))
    assert s.local_id == lid and s.history_complete
    src_jsonl = next((fake.home / "projects").glob(f"*/{cli}.jsonl"))
    assert fsutil.sha256_file(s.histories[0].jsonl) == fsutil.sha256_file(src_jsonl)
    assert not (other.state / "staging").exists() or not any((other.state / "staging").iterdir())

    # importing again is a no-op (all identical)
    again = b2.plan_import(bundle, sel(PERSONAL))
    assert not again.writes and not again.blocking_issues
    b2.discard(again)


def test_export_refuses_to_overwrite(fake, tmp_path):
    lid, _ = fake.add_session(WORK)
    out = tmp_path / "b.zip"
    out.write_text("x")
    with pytest.raises(BundleError, match="already exists"):
        fake.bridge().export(sel(WORK), [lid], False, out)


def test_bundle_with_unexpected_entries_is_rejected(fake, tmp_path):
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("manifest.json", json.dumps({"format": "sessionbridge-bundle/1", "sessions": [], "files": {}}))
        z.writestr("../../escape.txt", "x")
    with pytest.raises(BundleError, match="Unexpected"):
        fake.bridge().plan_import(evil, sel(PERSONAL))


def test_bundle_path_traversal_in_manifest_is_blocked(fake, tmp_path):
    lid, _ = fake.add_session(WORK)
    bundle = tmp_path / "b.zip"
    fake.bridge().export(sel(WORK), [lid], False, bundle)
    tampered = tmp_path / "t.zip"
    with zipfile.ZipFile(bundle) as zi, zipfile.ZipFile(tampered, "w") as zo:
        for n in zi.namelist():
            data = zi.read(n)
            if n == "manifest.json":
                m = json.loads(data)
                m["sessions"][0]["histories"][0]["project_dir"] = ".."
                m["sessions"][0]["histories"][0]["artifacts"][0]["rel"] = "../../../evil"
                data = json.dumps(m).encode()
            zo.writestr(n, data)
    plan = fake.bridge().plan_import(tampered, sel(PERSONAL))
    assert any(i.kind == "invalid-metadata" and i.blocking for i in plan.issues)


def test_corrupted_bundle_file_is_detected(fake, tmp_path):
    lid, _ = fake.add_session(WORK)
    bundle = tmp_path / "b.zip"
    fake.bridge().export(sel(WORK), [lid], False, bundle)
    tampered = tmp_path / "t.zip"
    with zipfile.ZipFile(bundle) as zi, zipfile.ZipFile(tampered, "w") as zo:
        for n in zi.namelist():
            zo.writestr(n, b"changed" if n == "files/000002" else zi.read(n))
    with pytest.raises(IntegrityError):
        fake.bridge().plan_import(tampered, sel(PERSONAL))
