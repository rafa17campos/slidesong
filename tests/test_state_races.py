"""The request / state layer: one edit at a time, jobs and edits that cannot step on each other, undo that
survives a failed save, and settings that cannot be emptied."""
import inspect
import io
import json
import os
import threading
import time
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from slidesong import analyze, api_images, api_projects, api_shots, immich, jobs, learn, plan, planning
from slidesong import remote, render, scores, store, suggest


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
    monkeypatch.setattr(api_shots, "SNIP_WAIT", 5)  # a lock left taken fails a test, it does not hold them all
    yield tmp_path
    store.running.pop("proj1", None)


@pytest.fixture
def client(env):
    from slidesong import app as A
    return TestClient(A.app)


def _shots(p):
    return {"shots": [{"slots": list(range(len(p["slots"])))}], "boundaries": []}


def test_an_edit_made_while_the_plan_is_built_is_not_held_up_and_the_plan_follows_it(env, monkeypatch):
    """The plan is made without the project's lock (Immich may hang); one made from shots that changed meanwhile
    is not stored: it is made again, and the project returned is the one its plan was built from."""
    _project(env)
    lk, built = store.lock("proj1"), []

    def build(p):
        built.append((len(p["slots"]), lk._is_owned()))
        if len(built) == 1:  # a shot split meanwhile, from another request
            t = threading.Thread(target=store.update, args=("proj1", lambda q: q["slots"].append(
                {"asset": "c", "start": 6, "end": 7})), kwargs={"undo": "cut shot 2 in two"})
            t.start()
            t.join(10)
            assert not t.is_alive()  # it went through while the plan was being made
        return _shots(p)
    monkeypatch.setattr(plan, "build", build)
    p = planning.ensure_plan("proj1")
    assert built == [(2, False), (3, False)]
    assert len(p["slots"]) == 3 and p["plan"]["shots"][0]["slots"] == [0, 1, 2]
    assert store.load("proj1")["plan"] == p["plan"] and store.load("proj1")["edit_rev"] == 1


def test_edits_that_keep_landing_get_the_plan_made_under_the_lock(env, monkeypatch):
    _project(env)
    lk, owned = store.lock("proj1"), []

    def build(p):
        owned.append(lk._is_owned())
        if not lk._is_owned():
            store.update("proj1", lambda q: q.update(theme=f"t{len(owned)}"), undo="change the theme")
        return _shots(p)
    monkeypatch.setattr(plan, "build", build)
    p = planning.ensure_plan("proj1")
    assert owned == [False] * planning.PLAN_TRIES + [True]
    assert p["theme"] == f"t{planning.PLAN_TRIES}" and store.load("proj1") == p


def test_a_plan_made_while_the_project_was_blocked_is_not_stored(env, monkeypatch):
    _project(env, plan={"shots": [{"slots": [0]}], "boundaries": []})

    def build(p):
        store.update("proj1", lambda q: q.update(frozen={"at": "x"}))
        return _shots(p)
    monkeypatch.setattr(plan, "build", build)
    p = planning.ensure_plan("proj1")
    assert p["frozen"] and p["plan"]["shots"][0]["slots"] == [0]  # the plan it was blocked with


def test_job_progress_written_meanwhile_does_not_make_the_plan_again(env, monkeypatch):
    _project(env)
    n = []

    def build(p):
        n.append(1)
        store.update("proj1", lambda q: q["jobs"].update(render={"progress": 0.5}))
        return _shots(p)
    monkeypatch.setattr(plan, "build", build)
    p = planning.ensure_plan("proj1")
    assert n == [1] and p["jobs"]["render"]["progress"] == 0.5 and p["plan"]["shots"]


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


def test_with_the_next_one_is_kept_across_a_shot_without_photo():
    """The plan pairs a shot with the next one that has a photo: an empty shot between them does not part them."""
    old = [{"asset": "a", "start": 0, "end": 3}, {"start": 3, "end": 4}, {"asset": "b", "start": 4, "end": 7}]
    new = [{"start": 0, "end": 3}, {"start": 3, "end": 4}, {"start": 4, "end": 7}]
    p = {"slots": old, "shot_overrides": {"0": "diptych_next"}}
    planning.reslot(p, old, [dict(x) for x in new])
    assert p["shot_overrides"] == {"0": "diptych_next"}
    # one more shot, with no photo, now between them: still the next one with a photo
    p = {"slots": old, "shot_overrides": {"0": "diptych_next"}}
    planning.reslot(p, old, [{"start": 0, "end": 3}, {"start": 3, "end": 3.5}, {"start": 3.5, "end": 4},
                             {"start": 4, "end": 7}])
    assert [s.get("asset") for s in p["slots"]] == ["a", None, None, "b"]
    assert p["shot_overrides"] == {"0": "diptych_next"}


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


def test_two_uploads_at_once_do_not_mix(env, monkeypatch):
    """Each upload is written to a file of its own: one landing while another is read does not take its file."""
    from starlette.datastructures import UploadFile
    d = _project(env)
    seen = []

    def duration(path):
        seen.append(path.name)
        if len(seen) == 1:  # while the first is checked, a second one comes and is stored
            api_projects.api_song("proj1", UploadFile(io.BytesIO(b"SECOND"), filename="b.mp3"))
        return 5.0
    monkeypatch.setattr(analyze, "duration", duration)
    r = api_projects.api_song("proj1", UploadFile(io.BytesIO(b"FIRST"), filename="a.mp3"))
    assert r["song"]["name"] == "a.mp3" and (d / "song.mp3").read_bytes() == b"FIRST"
    assert seen[0] != seen[1] and all(n.startswith("upload") and n.endswith(".part") for n in seen)
    assert not list(d.glob("upload*"))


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


def test_a_burst_looked_up_while_the_photo_changes_is_not_kept_for_the_new_one(env, client, monkeypatch):
    _project(env)
    monkeypatch.setattr(scores, "get", lambda ids: {})
    monkeypatch.setattr(immich, "_info", {})

    def burst_for(p, a):  # meanwhile, shot 1 got another photo
        store.update("proj1", lambda q: q["slots"][1].update(asset="c"))
        return ["b", "b2"]
    monkeypatch.setattr(suggest, "burst_for", burst_for)
    assert client.get("/api/projects/proj1/slots/1/burst").status_code == 200
    shot = store.load("proj1")["slots"][1]
    assert shot["asset"] == "c" and not shot.get("burst")
    monkeypatch.setattr(suggest, "burst_for", lambda p, a: [a, "c2"])  # nothing changes: it is remembered
    assert client.get("/api/projects/proj1/slots/1/burst").status_code == 200
    assert store.load("proj1")["slots"][1]["burst"] == ["c", "c2"]


class _LockSpy:
    """store.lock, telling when a request has got to it (and is waiting there while the test holds it)."""
    def __init__(self, monkeypatch):
        self.real, self.arrived = store.lock, threading.Semaphore(0)
        self.before = None  # called by a request just before it takes the lock
        main = threading.current_thread()

        @contextmanager
        def lock(pid):
            if threading.current_thread() is not main:
                if self.before:
                    self.before()
                self.arrived.release()
            with self.real(pid):
                yield
        monkeypatch.setattr(store, "lock", lock)

    def wait(self, n=1):
        for _ in range(n):
            assert self.arrived.acquire(timeout=10)


def test_deleting_waits_for_an_edit_in_flight(env, client, monkeypatch):
    d = _project(env)
    spy, out = _LockSpy(monkeypatch), []
    with spy.real("proj1"):  # an edit, or a job starting
        t = threading.Thread(target=lambda: out.append(client.delete("/api/projects/proj1").status_code))
        t.start()
        spy.wait()  # the deletion is at the lock, held here
        assert (d / "project.json").exists() and not out
    t.join(10)
    assert out == [200] and not d.exists()


def test_a_double_tap_on_delete_is_not_found_the_second_time(env, client, monkeypatch):
    d = _project(env)
    spy, out = _LockSpy(monkeypatch), []
    with spy.real("proj1"):  # both taps are past the first check, at the lock
        ts = [threading.Thread(target=lambda: out.append(client.delete("/api/projects/proj1",
                                                                       headers={"accept-language": "es"})))
              for _ in range(2)]
        for t in ts:
            t.start()
        spy.wait(2)
    for t in ts:
        t.join(10)
    assert sorted(r.status_code for r in out) == [200, 404] and not d.exists()
    assert next(r for r in out if r.status_code == 404).json()["detail"] == "Proyecto no encontrado"


def test_an_undo_checks_the_running_job_under_the_lock(env, client, monkeypatch):
    """An analysis that starts while an undo waits for the lock: the undo is refused, not made under it."""
    _project(env)
    store.update("proj1", lambda q: q.update(theme="beach"), undo="change the theme")
    spy = _LockSpy(monkeypatch)
    spy.before = lambda: store.running.__setitem__("proj1", "analyze")
    r = client.post("/api/projects/proj1/undo")
    assert r.status_code == 409 and store.load("proj1")["theme"] == "beach"


def test_a_job_waits_for_the_projects_lock(env):
    """A job starts under the project's lock: a check made under it (deleting, a new song) holds until it is done."""
    _project(env)
    lk = store.lock("proj1")
    held, free, calling, ran = (threading.Event() for _ in range(4))
    owned = []

    class Running(dict):  # whether run_job holds the project's lock when it marks the job
        def __setitem__(self, k, v):
            owned.append(lk._is_owned())
            super().__setitem__(k, v)

    def hold():
        with lk:
            held.set()
            free.wait(10)
    holder = threading.Thread(target=hold)
    holder.start()
    assert held.wait(10)
    real_running = store.running
    store.running = Running(real_running)
    try:
        def start():
            calling.set()
            jobs.run_job("proj1", "render", lambda progress: ran.set())
        runner = threading.Thread(target=start)
        runner.start()
        assert calling.wait(10)
        assert not ran.wait(0.3) and "proj1" not in store.running and runner.is_alive()
        free.set()
        assert ran.wait(10)
        runner.join(10)
        holder.join(10)
        assert owned == [True]
        for _ in range(500):  # the job's thread frees the project
            if "proj1" not in store.running:
                break
            time.sleep(0.01)
    finally:
        store.running = real_running
        free.set()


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


def test_a_snippet_prunes_only_its_projects(env, client, monkeypatch):
    d = _project(env)
    other = env / "p-two" / "snips"
    other.mkdir(parents=True)
    for f in (d / "snips" / "old.mp4", other / "old.mp4"):
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(b"x")
        os.utime(f, (time.time() - 7200, time.time() - 7200))
    monkeypatch.setattr(plan, "build", lambda p: {"shots": [{"slots": [0], "start": 0, "end": 3}], "boundaries": []})
    monkeypatch.setattr(immich, "asset_meta", lambda ids, people=None: {})
    monkeypatch.setattr(render, "render", lambda *a, **k: None)
    assert client.post("/api/projects/proj1/slots/0/snippet").status_code == 200
    assert not (d / "snips" / "old.mp4").exists() and (other / "old.mp4").exists()  # at start, all go (app.py)


def test_snippets_asked_for_at_once_are_made_one_by_one_each_in_its_file(env, client, monkeypatch):
    _project(env)
    monkeypatch.setattr(plan, "build", lambda p: {"shots": [{"slots": [0], "start": 0, "end": 3}], "boundaries": []})
    monkeypatch.setattr(immich, "asset_meta", lambda ids, people=None: {})
    making, most = [], []

    def make(p, assets, song, out, *a, **k):
        making.append(out)
        most.append(len(making))
        time.sleep(0.1)
        out.write_bytes(b"x")
        making.remove(out)
    monkeypatch.setattr(render, "render", make)
    got = []
    ask = lambda: got.append(client.post("/api/projects/proj1/slots/0/snippet").json()["file"])
    threads = [threading.Thread(target=ask) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert len(set(got)) == 3 and max(most) == 1
    assert all(client.get(f"/api/projects/proj1/files/{name}").content == b"x" for name in got)


@pytest.fixture
def snippets(env, monkeypatch):
    """A project whose previews are «made» at once; the photos of each one made."""
    _project(env)
    monkeypatch.setattr(plan, "build", lambda p: {"shots": [{"slots": [0], "start": 0, "end": 3}], "boundaries": []})
    monkeypatch.setattr(immich, "asset_meta", lambda ids, people=None: {})
    made = []
    monkeypatch.setattr(render, "render", lambda p, *a, **k: made.append(p["slots"][0]["asset"]))
    return made


def test_a_snippet_does_not_wait_for_ever_for_the_others(snippets, client, monkeypatch):
    monkeypatch.setattr(api_shots, "SNIP_WAIT", 0.05)
    with api_shots.snip_lock:
        r = client.post("/api/projects/proj1/slots/0/snippet", headers={"accept-language": "es"})
    assert r.status_code == 503 and r.json()["detail"].startswith("Se están haciendo otras vistas previas")
    assert not snippets
    assert client.post("/api/projects/proj1/slots/0/snippet").status_code == 200  # and it is free again
    assert client.post("/api/projects/proj1/slots/7/snippet").status_code == 404
    assert client.post("/api/projects/proj1/slots/0/snippet").status_code == 200  # also after a failed one


def test_a_snippet_that_waited_shows_the_project_as_it_is_then(snippets, client, monkeypatch):
    waiting = threading.Event()

    class Lock:
        real = api_shots.snip_lock

        def acquire(self, timeout):
            waiting.set()
            return self.real.acquire(timeout=timeout)

        def release(self):
            self.real.release()
    monkeypatch.setattr(api_shots, "snip_lock", Lock())
    got = []
    asked = threading.Thread(target=lambda: got.append(client.post("/api/projects/proj1/slots/0/snippet").status_code))
    with Lock.real:
        asked.start()
        assert waiting.wait(5)
        store.update("proj1", lambda p: p["slots"][0].update(asset="new"))
    asked.join(5)
    assert got == [200] and snippets == ["new"]


def test_an_edits_reply_has_that_edits_rev(env, client, monkeypatch):
    """Another edit landing between an edit and its reply: the reply's edit_rev is still that edit's, so «Undo» on
    its toast is refused rather than undoing the other one. The plan is made without holding up edits."""
    _project(env)
    real, lk, owned = store.update, store.lock("proj1"), []

    def update(pid, fn, **kw):
        p = real(pid, fn, **kw)
        if kw.get("undo") and p.get("edit_rev") == 1:
            real(pid, lambda q: q.update(theme="beach"), undo="change the theme")
        return p
    monkeypatch.setattr(store, "update", update)
    monkeypatch.setattr(plan, "build", lambda p: owned.append(lk._is_owned()) or _shots(p))
    r = client.post("/api/projects/proj1/shots/0/move", json={"factor": 0.5}).json()
    assert r["edit_rev"] == 1 and store.load("proj1")["edit_rev"] == 2 and owned and not any(owned)
    assert client.post("/api/projects/proj1/undo?expect_rev=1").status_code == 409
