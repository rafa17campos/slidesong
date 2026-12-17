"""The request / state layer: one edit at a time, jobs and edits that cannot step on each other, undo that
survives a failed save, and settings that cannot be emptied."""
import inspect
import io
import json
import os
import threading
import time

import pytest
from fastapi.testclient import TestClient

from slidesong import analyze, api_images, api_projects, api_shots, immich, jobs, learn, plan, planning
from slidesong import remote, scores, store, suggest


def _project(tmp_path, pid="proj1", **extra):
    d = tmp_path / pid
    d.mkdir()
    (d / "song.mp3").write_bytes(b"OLD SONG")
    proj = {"id": pid, "title": "t", "pace": "normal", "excluded": [], "renders": [], "jobs": {},
            "song": {"file": "song.mp3", "name": "a.mp3", "duration": 6, "beats": [0, 1, 2, 3, 4, 5], "features": {"rms": [1]}},
            "lines": [{"text": "uno", "start": 0, "end": 3}],
            "slots": [{"asset": "a", "lyric": "uno", "start": 0, "end": 3, "locked": True, "line_idx": [0]},
                      {"asset": "b", "lyric": "dos", "start": 3, "end": 6, "line_idx": []}],
            **extra}
    (d / "project.json").write_text(json.dumps(proj))
    return d


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    monkeypatch.setattr(planning, "repeated_photos", lambda p: [])
    monkeypatch.setattr(plan, "build", lambda p: {"shots": [{"slots": list(range(len(p["slots"])))}], "boundaries": []})
    monkeypatch.setattr(remote, "available", lambda: None)
    monkeypatch.setattr(learn, "log", lambda *a, **k: None)
    yield tmp_path
    store.running.pop("proj1", None)


@pytest.fixture
def client(env):
    from slidesong import app as A
    return TestClient(A.app)


def test_the_plan_is_built_and_stored_under_the_projects_lock(env, monkeypatch):
    """A shot split while the plan is built waits: a render gets the shots its plan was made from."""
    _project(env)
    edit, waited = [], []

    def build(p):
        t = threading.Thread(target=store.update, args=("proj1", lambda q: q["slots"].append(
            {"asset": "c", "start": 6, "end": 7})), kwargs={"undo": "cut shot 2 in two"})
        t.start()
        t.join(0.3)
        edit.append(t)
        waited.append(t.is_alive())
        return {"shots": [{"slots": list(range(len(p["slots"])))}], "boundaries": []}
    monkeypatch.setattr(plan, "build", build)
    p = planning.ensure_plan("proj1")
    edit[0].join()
    assert waited == [True]
    assert len(p["slots"]) == 2 and p["plan"]["shots"][0]["slots"] == [0, 1]
    assert len(store.load("proj1")["slots"]) == 3  # the edit went through after it


def test_a_new_pace_takes_each_shots_choices_along_with_its_photo(env, client, monkeypatch):
    _project(env, shot_overrides={"0": "zoom_in", "1": "diptych_next"}, move={"1": 0.5}, pair_overrides={"1": "x"},
             transition_overrides={"0": "fade"})
    p = store.load("proj1")
    p["shot_overrides"]["7"] = "zoom_out"  # a shot that is not there: goes
    store.save(p)
    # one more shot at the start: a moves to shot 1, b to shot 2
    new = [{"start": 0, "end": 1}, {"start": 1, "end": 3}, {"start": 3, "end": 6}]
    monkeypatch.setattr(analyze, "plan_slots", lambda *a: [dict(s) for s in new])
    r = client.patch("/api/projects/proj1", json={"pace": "fast"})
    assert r.status_code == 200, r.text
    p = store.load("proj1")
    assert [s.get("asset") for s in p["slots"]] == [None, "a", "b"]
    assert p["shot_overrides"] == {"1": "zoom_in"}  # b's «with the next one» has no next one any more
    assert p["move"] == {"2": 0.5} and p["pair_overrides"] == {"2": "x"} and p["transition_overrides"] == {}


def test_a_choice_whose_photo_is_dropped_goes_too():
    old = [{"asset": "a", "start": 0, "end": 3}, {"asset": "b", "start": 3, "end": 6}]
    new = [{"start": 0, "end": 6}]
    p = {"slots": old, "move": {"0": 0.2, "1": 0.9}}
    planning.reslot(p, old, new)
    assert p["slots"][0]["asset"] == "a" and p["move"] == {"0": 0.2}


def test_a_job_started_while_a_song_uploads_keeps_the_old_song(env, client, monkeypatch):
    d = _project(env)

    def duration(path):  # while the file was being read, an analysis started
        store.running["proj1"] = "analyze"
        return 5.0
    monkeypatch.setattr(analyze, "duration", duration)
    r = client.post("/api/projects/proj1/song", files={"file": ("new.mp3", io.BytesIO(b"x"), "audio/mpeg")})
    assert r.status_code == 409
    assert (d / "song.mp3").read_bytes() == b"OLD SONG" and not list(d.glob("upload*"))
    assert store.load("proj1")["slots"]


def test_uploads_are_not_read_on_the_event_loop():
    for fn in (api_projects.api_create, api_projects.api_song, api_images.api_add_images):
        assert not inspect.iscoroutinefunction(fn)


def test_a_job_whose_first_write_fails_frees_the_project(env):
    jobs.run_job("gone-1", "render", lambda progress: None)  # no such project: its first write fails
    for _ in range(100):
        if "gone-1" not in store.running:
            break
        time.sleep(0.02)
    assert "gone-1" not in store.running and "gone-1" not in store.cancels


def test_settings_that_cannot_be_empty_refuse_null(env, client):
    _project(env)
    for k in ("lyrics", "title", "pace", "people", "tuning"):
        r = client.patch("/api/projects/proj1", json={k: None})
        assert r.status_code == 400, k
    assert store.load("proj1")["title"] == "t"
    assert client.patch("/api/projects/proj1", json={"date_from": None, "album_id": None}).status_code == 200


def test_a_swap_is_checked_against_the_shots_as_they_are(env, client):
    _project(env)
    shown = {"a": "a", "b": "b"}
    r = client.post("/api/projects/proj1/exchange", json={"a": 0, "b": 1, "expect": shown})
    assert r.status_code == 200 and [s["asset"] for s in r.json()["slots"]] == ["b", "a"]
    r = client.post("/api/projects/proj1/exchange", json={"a": 0, "b": 1, "expect": shown})  # the second tap
    assert r.status_code == 409 and "already changed" in r.json()["detail"]
    assert [s["asset"] for s in store.load("proj1")["slots"]] == ["b", "a"]
    es = client.post("/api/projects/proj1/exchange", json={"a": 0, "b": 1, "expect": shown},
                     headers={"accept-language": "es"})
    assert es.json()["detail"] == "Las fotos de esos planos ya habían cambiado"
    assert client.post("/api/projects/proj1/exchange", json={"a": 0, "b": 5}).status_code == 404
    assert client.post("/api/projects/proj1/exchange", json={"a": 0, "b": 1}).status_code == 200  # no expect: as before


def test_a_burst_looked_up_while_the_shots_change_does_not_fail(env, client, monkeypatch):
    _project(env)
    monkeypatch.setattr(scores, "get", lambda ids: {})
    monkeypatch.setattr(immich, "_info", {})

    def burst_for(p, a):  # meanwhile, the shots were made again: shot 1 is gone
        store.update("proj1", lambda q: q.update(slots=q["slots"][:1]))
        return ["b", "b2"]
    monkeypatch.setattr(suggest, "burst_for", burst_for)
    r = client.get("/api/projects/proj1/slots/1/burst")
    assert r.status_code == 200 and len(store.load("proj1")["slots"]) == 1


def test_deleting_waits_for_an_edit_in_flight(env, client):
    d = _project(env)
    out = []
    with store.lock("proj1"):  # an edit, or a job starting
        t = threading.Thread(target=lambda: out.append(client.delete("/api/projects/proj1").status_code))
        t.start()
        t.join(0.3)
        assert t.is_alive() and (d / "project.json").exists()
    t.join()
    assert out == [200] and not d.exists()


def test_no_job_starts_on_a_project_being_deleted(env, client):
    _project(env)
    store.running["proj1"] = "render"
    assert client.delete("/api/projects/proj1").status_code == 409
    assert store.load("proj1")


def test_old_snippets_go_from_every_project_and_videos_stay(env):
    for pid in ("p-one", "p-two"):
        d = env / pid
        (d / "snips").mkdir(parents=True)
        (d / "renders").mkdir()
        for f in (d / "snips" / "old.mp4", d / "renders" / "old.mp4"):
            f.write_bytes(b"x")
            os.utime(f, (time.time() - 7200, time.time() - 7200))
        (d / "snips" / "new.mp4").write_bytes(b"x")
    api_shots.prune_snippets()
    for pid in ("p-one", "p-two"):
        assert sorted(f.name for f in (env / pid / "snips").iterdir()) == ["new.mp4"]
        assert (env / pid / "renders" / "old.mp4").exists()


def test_the_plan_in_an_edits_reply_is_that_edits(env, client, monkeypatch):
    """Another edit landing between an edit and its reply waits: «Undo» on the toast undoes the right one."""
    _project(env)
    real, other = store.update, []

    def update(pid, fn, **kw):
        p = real(pid, fn, **kw)
        if not other:
            t = threading.Thread(target=real, args=(pid, lambda q: q.update(theme="beach")),
                                 kwargs={"undo": "change the theme"})
            t.start()
            t.join(0.3)
            other.append(t)
        return p
    monkeypatch.setattr(store, "update", update)
    r = client.post("/api/projects/proj1/shots/0/move", json={"factor": 0.5}).json()
    other[0].join()
    assert r["edit_rev"] == 1 and store.load("proj1")["edit_rev"] == 2
