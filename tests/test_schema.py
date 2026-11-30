"""project.json carries its version; older ones are brought up to date, newer ones refused (schema.py)."""
import json

import pytest
from fastapi.testclient import TestClient

from slidesong import app as A, schema
from slidesong import store

OLD = {"id": "old-1", "title": "Before kinds", "slots": [{"start": 0, "end": 4, "lyric": "", "asset": None}],
       "updated": "2026-07-01T10:00:00"}


def test_an_old_project_is_brought_up_to_date():
    p = json.loads(json.dumps(OLD))
    assert schema.upgrade(p) is True
    assert p["schema"] == schema.VERSION and p["source"] == "immich"
    assert p["people"] == [] and p["renders"] == [] and p["jobs"] == {}
    assert p["slots"] == OLD["slots"]  # what it had stays
    assert schema.upgrade(p) is False  # once is enough


def test_the_default_lists_are_not_shared_between_projects():
    a, b = {"id": "a"}, {"id": "b"}
    schema.upgrade(a), schema.upgrade(b)
    a["people"].append("Mia")
    assert b["people"] == []


def test_a_project_of_a_newer_slidesong_is_refused():
    with pytest.raises(schema.TooNew):
        schema.upgrade({"id": "x", "schema": schema.VERSION + 1})


@pytest.fixture
def projects(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    for p in (OLD, {**OLD, "id": "new-1", "schema": schema.VERSION + 1}):
        (tmp_path / p["id"]).mkdir()
        (tmp_path / p["id"] / "project.json").write_text(json.dumps(p))
    return tmp_path


def test_start_stores_older_projects_up_to_date_and_leaves_newer_ones(projects):
    (projects / "new-1" / "upload.mp3.part").write_bytes(b"half")
    A.cleanup_after_restart()
    old = json.loads((projects / "old-1" / "project.json").read_text())
    assert old["schema"] == schema.VERSION and old["updated"] == OLD["updated"]  # not a change of the project
    assert json.loads((projects / "new-1" / "project.json").read_text())["schema"] == schema.VERSION + 1
    assert not (projects / "new-1" / "upload.mp3.part").exists()  # still cleaned up


def test_the_api_reads_old_projects_and_explains_newer_ones(projects):
    c = TestClient(A.app)
    assert c.get("/api/projects/old-1").json()["source"] == "immich"
    r = c.get("/api/projects/new-1", headers={"accept-language": "es"})
    assert r.status_code == 409 and "más nuevo" in r.json()["detail"]
    pid = c.post("/api/projects", data={"title": "Nuevo"}).json()["id"]
    assert json.loads((projects / pid / "project.json").read_text())["schema"] == schema.VERSION


def test_undoing_a_step_from_before_keeps_what_the_upgrade_added():
    from slidesong import history
    before = {"id": "u", "title": "t", "slots": [], "people": ["Mia"]}  # no kind, no title_overlay yet
    step = history.snapshot(before)
    p = json.loads(json.dumps(before))
    schema.upgrade(p)
    p["people"] = ["Leo"]
    history.restore(p, step)
    assert p["people"] == ["Mia"]  # the step's own change is undone
    assert p["source"] == "immich" and p["title_overlay"] == ""  # what the upgrade added stays


def test_a_project_of_a_newer_slidesong_can_still_be_deleted(projects):
    c = TestClient(A.app)
    assert c.delete("/api/projects/new-1").status_code == 200 and not (projects / "new-1").exists()
