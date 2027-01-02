"""The photos the app adds on its own (a second photo beside another, the one of a shot cut in two): never one that
shows something sensitive, nor one that might."""
import json
from datetime import datetime, timezone

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from slidesong import app, immich, insights, plan, planning, remote, scores, store

PHOTO = {"w": 3000, "h": 4000, "date": "2026-08-15T12:00:00", "type": "IMAGE"}


@pytest.fixture
def pair(monkeypatch):
    """pair(analysis of the other photo) -> the second photo found in the burst and the one found in the day."""
    when = datetime(2026, 8, 15, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(immich, "_info", {"a": PHOTO, "b": PHOTO})
    monkeypatch.setattr(immich, "_info_one", lambda a: PHOTO)
    monkeypatch.setattr(immich, "candidates", lambda *a, **k: (["a", "b"], [when] * 2, np.zeros(2, bool), None))
    monkeypatch.setattr(plan, "aspect_of", lambda a, m: 0.75)
    monkeypatch.setattr(insights, "URL", "")
    monkeypatch.setattr(remote, "URL", "http://gpu.test")
    monkeypatch.setattr(remote, "TOKEN", "t")
    monkeypatch.setattr(remote, "analyses", True)

    def go(record):
        monkeypatch.setattr(scores, "get", lambda ids: {"b": record} if record else {})
        project = {"assets": {"b": {"faces": []}}}
        shot = {"asset": "a", "burst": ["a", "b"]}
        return plan.burst_partner(project, shot, {"a"}, {}), plan.day_partner(project, shot, {"a"})
    return go


def test_a_photo_not_analysed_yet_waits(pair):
    assert pair(None) == (None, None)
    assert pair({"aesthetic": 5.0}) == (None, None)  # scores, but no tags yet
    assert pair({"aesthetic": 5.0, "tags": ["swimwear"]}) == (None, None)
    assert pair({"aesthetic": 5.0, "tags": ["dog"]}) == ("b", "b")


def test_without_photo_analysis_nothing_is_waited_for(pair, monkeypatch):
    monkeypatch.setattr(remote, "URL", "")
    assert pair(None) == ("b", None)


def test_a_worker_that_cannot_analyse_photos_holds_nothing_back(pair, monkeypatch):
    monkeypatch.setattr(remote, "analyses", False)
    assert pair(None) == ("b", None) and pair({"aesthetic": 5.0}) == ("b", "b")
    monkeypatch.setattr(insights, "URL", "http://insights.test")  # but another app gives the tags
    monkeypatch.setattr(insights, "TOKEN", "t")
    assert pair(None) == (None, None)
    monkeypatch.setattr(remote, "URL", "")
    assert pair(None) == (None, None)


def test_until_the_worker_answers_it_goes_by_the_tags_there_are(pair, monkeypatch, tmp_path):
    get = scores.get
    monkeypatch.setattr(remote, "analyses", None)
    monkeypatch.setattr(scores, "DATA", tmp_path)
    monkeypatch.setattr(scores, "DB", tmp_path / "scores.sqlite")
    monkeypatch.setattr(scores, "ACTIVE", tmp_path / "scorer.json")
    scores.put([{"id": "x", "aesthetic": 5.0}])
    assert pair(None) == ("b", None)
    monkeypatch.setattr(scores, "get", get)
    scores.add_tags([{"id": "x", "tags": []}])
    assert pair(None) == (None, None)


def test_whether_there_are_tags_is_looked_up_once_until_something_is_stored(monkeypatch, tmp_path):
    monkeypatch.setattr(scores, "DATA", tmp_path)
    monkeypatch.setattr(scores, "DB", tmp_path / "scores.sqlite")
    monkeypatch.setattr(scores, "ACTIVE", tmp_path / "scorer.json")
    conn, scans = scores._conn, []

    def traced():
        c = conn()
        c.set_trace_callback(lambda q: " like " in q and scans.append(q))
        return c
    monkeypatch.setattr(scores, "_conn", traced)
    scores.put([{"id": "x", "aesthetic": 5.0}])
    assert [scores.any_tags() for _ in range(50)] == [False] * 50 and len(scans) == 1
    scores.put([{"id": "y", "aesthetic": 5.0}])
    assert [scores.any_tags() for _ in range(50)] == [False] * 50 and len(scans) == 2
    scores.add_tags([{"id": "x", "tags": []}])
    assert [scores.any_tags() for _ in range(50)] == [True] * 50 and len(scans) == 3


@pytest.mark.parametrize("lacks", ["scorer", "tagger"])  # without scores, a photo gets no tags either
def test_the_worker_says_whether_it_can_analyse_photos(monkeypatch, lacks):
    for name, value in {"URL": "http://gpu.test", "TOKEN": "t", "analyses": None}.items():
        monkeypatch.setattr(remote, name, value)
    says = {}

    def get(url, params, timeout):
        if not says:
            raise httpx.ConnectError("off")
        return httpx.Response(200, json={**says, "proofs": [remote.proof("t", params["nonce"])]})
    monkeypatch.setattr(remote.httpx, "get", get)
    assert remote.health() is None and remote.analyses is None
    says.update({"scorer": True, "tagger": True, lacks: False})
    assert remote.health() and remote.analyses is False
    says[lacks] = True
    assert remote.health() and remote.analyses is True
    says.clear()
    assert remote.health() is None and remote.analyses is True  # switched off: as it last said


@pytest.mark.parametrize("mode, tags, photo", [("avoid", None, None), ("avoid", ["swimwear"], None), ("avoid", ["dog"], "b"),
                                               ("show", None, "b")])
def test_a_shot_cut_in_two_gets_no_photo_that_might_be_sensitive(pair, monkeypatch, tmp_path, mode, tags, photo):
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    monkeypatch.setattr(planning, "ensure_plan", lambda pid: {**store.load(pid), "plan": {"shots": [], "boundaries": []}})
    monkeypatch.setattr(scores, "get", lambda ids: {"b": {"tags": tags}} if tags else {})
    (tmp_path / "proj1").mkdir()
    (tmp_path / "proj1" / "project.json").write_text(json.dumps({
        "id": "proj1", "title": "t", "shirtless": mode, "lines": [], "song": {"duration": 6, "beats": []},
        "slots": [{"asset": "a", "burst": ["a", "b"], "start": 0, "end": 6}]}))
    r = TestClient(app.app).post("/api/projects/proj1/slots/0/split")
    assert r.status_code == 200 and [s.get("asset") for s in r.json()["slots"]] == ["a", photo]
