"""The undo history stays small, is not read on every poll, and a failed save does not lose a step."""
import json
import os

import pytest
from fastapi.testclient import TestClient

from slidesong import history, learn, planning, remote, store


def test_history_is_kept_under_a_size(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "MAX_BYTES", 3000)
    for n in range(6):
        history.push(tmp_path, f"edit {n}", {"slots": [{"asset": str(n), "why": "x" * 900}]})
    h = history.read(tmp_path)
    assert (tmp_path / "history.json").stat().st_size <= 3000
    assert h["undo"][-1]["label"] == "edit 5" and len(h["undo"]) < 6
    monkeypatch.setattr(history, "MAX_BYTES", 10)  # one step bigger than the limit: still kept
    history.push(tmp_path, "big", {"slots": [{"why": "x" * 900}]})
    assert [e["label"] for e in history.read(tmp_path)["undo"]] == ["big"]


def test_the_undo_labels_are_served_without_reading_the_history(tmp_path, monkeypatch):
    history.push(tmp_path, "uno", {"title": "a"})
    real = history.read
    monkeypatch.setattr(history, "read", lambda d: pytest.fail("read on a poll"))
    assert history.summary(tmp_path) == {"undo": "uno", "redo": None}
    assert history.summary(tmp_path) == {"undo": "uno", "redo": None}
    monkeypatch.setattr(history, "read", real)
    # changed by something else (a restored backup): read again
    (tmp_path / "history.json").write_text(json.dumps({"undo": [], "redo": [{"label": "dos", "state": {}}]}))
    os.utime(tmp_path / "history.json", ns=(1, 1))
    assert history.summary(tmp_path) == {"undo": None, "redo": "dos"}
    history.clear(tmp_path)
    assert history.summary(tmp_path) == {"undo": None, "redo": None}


def test_a_failed_save_keeps_the_undo_step(tmp_path, monkeypatch):
    from slidesong import app as A
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    monkeypatch.setattr(planning, "ensure_plan", lambda pid: {**store.load(pid), "plan": {"shots": [], "boundaries": []}})
    monkeypatch.setattr(remote, "available", lambda: None)
    monkeypatch.setattr(learn, "log", lambda *a, **k: None)
    (tmp_path / "proj1").mkdir()
    (tmp_path / "proj1" / "project.json").write_text(json.dumps(
        {"id": "proj1", "title": "t", "excluded": [], "slots": [{"asset": "a", "start": 0, "end": 3, "locked": True}]}))
    c = TestClient(A.app, raise_server_exceptions=False)
    c.post("/api/projects/proj1/slots/0", json={"action": "unlock"})
    real = store.save

    def broken(p, touch=True):
        raise OSError("disk full")
    monkeypatch.setattr(store, "save", broken)
    assert c.post("/api/projects/proj1/undo").status_code == 500
    monkeypatch.setattr(store, "save", real)
    assert history.summary(tmp_path / "proj1") == {"undo": "unpin the photo of shot 1", "redo": None}
    assert store.load("proj1")["slots"][0]["locked"] is False
    assert c.post("/api/projects/proj1/undo").json()["slots"][0]["locked"] is True
