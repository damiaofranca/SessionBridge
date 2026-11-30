from __future__ import annotations

import json

from conftest import PERSONAL, WORK, sel

from sessionbridge.parser import encode_project_dir


def test_encode_project_dir_matches_claude_code():
    assert encode_project_dir(r"C:\Users\me\Projects\Fairway") == "C--Users-me-Projects-Fairway"
    assert encode_project_dir("/home/me/my_proj.v2") == "-home-me-my-proj-v2"


def test_scan_finds_accounts_and_orgs_and_ignores_noise(fake):
    b = fake.bridge()
    refs = {o.ref for o in b.organizations()}
    assert refs == {f"{PERSONAL[0]}/{PERSONAL[1]}", f"{WORK[0]}/{WORK[1]}", f"{WORK[0]}/cccccccc-cccc-4ccc-8ccc-cccccccccccc"}


def test_parse_session_locates_history_and_artifacts(fake):
    lid, cli = fake.add_session(PERSONAL, "Hello")
    b = fake.bridge()
    [s] = b.sessions(b.resolve_org(sel(PERSONAL)))
    assert s.valid and s.local_id == lid and s.title == "Hello"
    assert s.history_complete
    assert s.histories[0].jsonl.name == f"{cli}.jsonl"
    assert s.histories[0].artifacts_dir is not None


def test_history_found_even_when_cwd_changed(fake):
    lid, cli = fake.add_session(PERSONAL, cwd="/old/place")
    meta = fake.metadata(PERSONAL, lid)
    data = json.loads(meta.read_text())
    data["cwd"] = data["originCwd"] = "/somewhere/else"
    meta.write_text(json.dumps(data))
    b = fake.bridge()
    [s] = b.sessions(b.resolve_org(sel(PERSONAL)))
    assert s.history_complete
    assert s.histories[0].jsonl.parent.name == encode_project_dir("/old/place")


def test_invalid_metadata_is_reported_not_raised(fake):
    (fake.org_dir(PERSONAL) / "local_broken.json").write_text("{not json", encoding="utf-8")
    lid, _ = fake.add_session(PERSONAL)
    data = json.loads(fake.metadata(PERSONAL, lid).read_text())
    data["sessionId"] = "local_other"
    fake.metadata(PERSONAL, lid).write_text(json.dumps(data))
    b = fake.bridge()
    sessions = {s.local_id: s for s in b.sessions(b.resolve_org(sel(PERSONAL)))}
    assert not sessions["local_broken"].valid
    assert "does not match" in sessions[lid].errors[0]


def test_selectors(fake):
    lid, cli = fake.add_session(PERSONAL)
    b = fake.bridge()
    org = b.resolve_org(PERSONAL[0][:4])  # account prefix with a single org
    assert org.uuid == PERSONAL[1]
    assert b.select_sessions(org, [lid[6:14]], False)[0].local_id == lid
    assert b.select_sessions(org, [cli[:8]], False)[0].local_id == lid


def test_ambiguous_account_selector(fake):
    import pytest

    from sessionbridge.errors import SelectionError

    with pytest.raises(SelectionError, match="ambiguous"):
        fake.bridge().resolve_org(WORK[0][:8])  # work account has two orgs
