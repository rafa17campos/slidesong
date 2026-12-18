import importlib
import json

import pytest
from slidesong import jobs, remote


@pytest.fixture
def worker(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKER_TOKEN", "slide-tok")
    monkeypatch.setenv("WORKER_TOKENS", "photo-library:lib-tok, other:x-tok")
    monkeypatch.setenv("WORKER_DIR", str(tmp_path))
    monkeypatch.delenv("IMMICH_URL", raising=False)
    monkeypatch.delenv("IMMICH_API_KEY", raising=False)
    monkeypatch.delenv("SLIDESONG_IMAGES_URL", raising=False)
    from slidesong import worker as w
    return importlib.reload(w)


def test_each_client_has_its_own_token(worker):
    assert worker.auth("Bearer slide-tok") == "slidesong"
    assert worker.auth("Bearer lib-tok") == "photo-library"
    with pytest.raises(Exception):
        worker.auth("Bearer nope")


def test_photo_source_per_client(worker, monkeypatch):
    with pytest.raises(Exception):  # no Immich key and no Slidesong to go through
        worker._can_fetch("photo-library")
    monkeypatch.setenv("SLIDESONG_IMAGES_URL", "http://app:8096")
    worker._can_fetch("slidesong")  # through Slidesong: only for Slidesong
    with pytest.raises(Exception):
        worker._can_fetch("photo-library")
    monkeypatch.setattr(worker, "IMMICH", "http://immich:2283")
    monkeypatch.setattr(worker, "IMMICH_KEY", "k")
    worker._can_fetch("photo-library")  # with its own Immich key, for anyone


def _recording_script(monkeypatch, worker, records=()):
    """Popen standing in for an analyser: {"input": its input file, "env": its environment}."""
    monkeypatch.setattr(worker, "_venv_python", lambda folder: None)
    calls = {}

    class Proc:
        returncode = 0

        def poll(self):
            return 0

    def popen(cmd, env=None, **kw):
        calls["input"] = json.loads(open(cmd[-2], encoding="utf-8").read())
        calls["env"] = env
        open(cmd[-1], "w").write("".join(json.dumps(r) + "\n" for r in records))
        return Proc()
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", popen)
    return calls


def test_scripts_get_immich_as_the_source_when_the_worker_has_a_key(worker, monkeypatch, tmp_path):
    monkeypatch.setattr(worker, "IMMICH", "http://immich:2283")
    monkeypatch.setattr(worker, "IMMICH_KEY", "k")
    (tmp_path / "analyser.json").write_text(json.dumps({"kind": "tagger", "credentials": "env"}))
    calls = _recording_script(monkeypatch, worker)
    worker._run_script(tmp_path, "tag.py", [{"id": "a"}], tmp_path, lambda x: None, "r.json")
    assert calls["input"] == {"immich_url": "http://immich:2283", "items": [{"id": "a"}]}
    # the key in the environment, never in a file; other clients' tokens not at all
    assert calls["env"]["ANALYSER_IMMICH_KEY"] == "k" and "ANALYSER_TOKEN" not in calls["env"]
    assert not {"WORKER_TOKEN", "WORKER_TOKENS", "IMMICH_API_KEY"} & set(calls["env"])
    assert not (tmp_path / "in.json").exists()


def test_scripts_get_the_token_through_slidesong_without_a_key(worker, monkeypatch, tmp_path):
    monkeypatch.setenv("SLIDESONG_IMAGES_URL", "http://app:8096")
    source, env = worker._script_source({"credentials": "env"})
    assert source == {"images_url": "http://app:8096"}
    assert env["ANALYSER_TOKEN"] == "slide-tok" and "ANALYSER_IMMICH_KEY" not in env and "WORKER_TOKEN" not in env


def test_an_older_analyser_still_finds_its_key_in_its_input_for_now(worker, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(worker, "IMMICH", "http://immich:2283")
    monkeypatch.setattr(worker, "IMMICH_KEY", "k")
    (tmp_path / "analyser.json").write_text(json.dumps({"kind": "tagger", "name": "mine", "script": "tag.py"}))
    calls = _recording_script(monkeypatch, worker, [{"id": "a", "tags": []}])
    worker._run_script(tmp_path, "tag.py", [{"id": "a"}], tmp_path, lambda x: None, "r.json")
    assert calls["input"]["immich_key"] == "k" and calls["env"]["ANALYSER_IMMICH_KEY"] == "k"
    assert not (tmp_path / "in.json").exists()  # not left behind
    assert '"credentials": "env"' in capsys.readouterr().out
    monkeypatch.setattr(worker, "IMMICH_KEY", "")
    assert worker._script_source({})[0]["token"] == "slide-tok"
    for folder in (worker.SCORER_DIR, worker.TAGGER_DIR):  # the shipped ones read the environment
        assert worker.analyser(folder)["credentials"] == "env"


def test_an_analyser_giving_no_record_at_all_is_logged(worker, monkeypatch, tmp_path, capsys):
    (tmp_path / "analyser.json").write_text(json.dumps({"kind": "tagger", "credentials": "env"}))
    _recording_script(monkeypatch, worker)
    worker._run_script(tmp_path, "tag.py", [{"id": "a"}, {"id": "b"}], tmp_path, lambda x: None, "r.json")
    assert "warning: tag.py gave no record for any of 2 items" in capsys.readouterr().out
    worker._run_script(tmp_path, "tag.py", [], tmp_path, lambda x: None, "r.json")
    assert "no record" not in capsys.readouterr().out


class FakeClient:
    """httpx.Client standing in for Immich: get(path, params) -> answer(path, params)."""
    answer = None

    def __init__(self, **kw):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def get(self, path, params=None):
        return type(self).answer(path, params)


def test_faces_are_looked_up_when_missing(worker, monkeypatch):
    import httpx
    monkeypatch.setattr(worker, "IMMICH", "http://immich:2283")
    monkeypatch.setattr(worker, "IMMICH_KEY", "k")
    faces = [{"boundingBoxX1": 10, "boundingBoxY1": 20, "boundingBoxX2": 30, "boundingBoxY2": 40,
              "imageWidth": 100, "imageHeight": 200,
              "person": {"name": "Nico", "id": "1c0d9a7e-5b8f-4a2e-9d3c-7f6e5d4c3b2a"}}]
    monkeypatch.setattr(httpx, "Client", type("C", (FakeClient,), {
        "answer": staticmethod(lambda path, params: httpx.Response(200, json=faces))}))
    items = [{"id": "a"}, {"id": "b", "faces": []}]
    assert worker._immich_faces(items) == set()
    assert items[0]["faces"] == [{"box": [0.1, 0.1, 0.3, 0.2], "name": "Nico",
                                  "person_id": "1c0d9a7e-5b8f-4a2e-9d3c-7f6e5d4c3b2a"}] and items[1]["faces"] == []


def test_faces_immich_did_not_give_stay_unknown(worker, monkeypatch):
    import httpx
    monkeypatch.setattr(worker, "IMMICH", "http://immich:2283")
    monkeypatch.setattr(worker, "IMMICH_KEY", "k")

    def answer(path, params):
        i = params["id"]
        if i == "down":
            raise httpx.ConnectError("down")
        if i == "denied":
            return httpx.Response(403, json={"message": "Missing permission"})
        if i == "odd":
            return httpx.Response(200, text="<html>")
        return httpx.Response(200, json=[])
    monkeypatch.setattr(httpx, "Client", type("C", (FakeClient,), {"answer": staticmethod(answer)}))
    items = [{"id": i} for i in ("down", "denied", "odd", "none")]
    assert worker._immich_faces(items) == {"down", "denied", "odd"}
    assert [it.get("faces") for it in items] == [None, None, None, []]  # unknown, not "no faces"


def test_photos_without_known_faces_are_left_out_of_the_scores(worker, monkeypatch, tmp_path):
    monkeypatch.setattr(worker, "_scorer_python", lambda: "python")
    monkeypatch.setattr(worker, "_can_fetch", lambda client: None)
    monkeypatch.setattr(worker, "_immich_faces", lambda data: {"b"})
    sent = []
    monkeypatch.setattr(worker, "_analyse", lambda folder, kind, script, data, d, prog, mode: sent.extend(data))
    started = {}
    monkeypatch.setattr(worker, "_start", lambda kind, fn, client, limit: started.update(fn=fn, limit=limit) or "j")
    import asyncio
    asyncio.run(worker.post_score(json.dumps([{"id": "a"}, {"id": "b"}]), "", "slidesong"))
    started["fn"](tmp_path, _prog())
    assert sent == [{"id": "a"}] and started["limit"] == worker.job_limit("score", 2)
    monkeypatch.setattr(worker, "_immich_faces", lambda data: {"a", "b"})
    sent.clear()
    started["fn"](tmp_path, _prog())
    assert sent == [] and json.loads((tmp_path / "result.json").read_text()) == []


def test_health_tells_the_scorer_version_and_tagger_model(worker):
    h = worker.health()
    assert h["scorer_version"] == 4 and h["tagger_model"] == "ram_plus_swin_large_14m"
    assert {"ok", "busy", "scorer", "tagger"} <= set(h)


def test_unknown_jobs_are_404(worker):
    for fn in (worker.job, worker.result, worker.cancel, worker.delete):
        with pytest.raises(Exception) as e:
            fn("gone", "slidesong")
        assert getattr(e.value, "status_code", None) == 404


def test_a_token_with_other_characters_is_refused_not_an_error(worker):
    for header in ("Bearer slide-tök", "Bearer ☃"):
        with pytest.raises(Exception) as e:
            worker.auth(header)
        assert e.value.status_code == 401


def _wait_for(cond, seconds=5):
    import time
    end = time.monotonic() + seconds
    while not cond():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


def test_a_job_is_only_seen_by_the_client_that_started_it(worker):
    jid = worker._start("tag", lambda d, prog: (d / "result.json").write_text("[]"), "photo-library", 60)
    _wait_for(lambda: worker._jobs[jid]["state"] == "done")
    for fn in (worker.job, worker.result, worker.cancel, worker.delete):
        with pytest.raises(Exception) as e:
            fn(jid, "slidesong")
        assert e.value.status_code == 404
    assert worker.job(jid, "photo-library")["state"] == "done" and "client" not in worker.job(jid, "photo-library")
    worker.delete(jid, "photo-library")
    assert jid not in worker._jobs and not (worker.WORK / jid).exists()


def test_busy_worker_refuses_a_second_job(worker):
    worker._busy.acquire()
    try:
        with pytest.raises(Exception) as e:
            worker._start("tag", lambda d, prog: None, "slidesong", 60)
        assert e.value.status_code == 409
    finally:
        worker._busy.release()


def test_a_job_that_cannot_start_leaves_the_worker_free(worker, monkeypatch):
    monkeypatch.setattr(worker, "WORK", worker.WORK / "missing" / "deeper")  # mkdir fails
    with pytest.raises(FileNotFoundError):
        worker._start("tag", lambda d, prog: None, "slidesong", 60)
    assert not worker._busy.locked()


def test_a_job_past_its_time_is_stopped_with_its_script(worker, monkeypatch, tmp_path):
    import subprocess
    killed = []

    class Proc:
        returncode = None

        def poll(self):
            return self.returncode

        def kill(self):
            killed.append(True)
            self.returncode = -9

        def wait(self):
            return self.returncode
    monkeypatch.setattr(worker, "_venv_python", lambda folder: None)
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: Proc())
    monkeypatch.setattr(worker.time, "sleep", lambda s: None)
    jid = worker._start("tag", lambda d, prog: worker._run_script(tmp_path, "tag.py", [{"id": "a"}], d, prog,
                                                                    "result.json"), "slidesong", 0)
    _wait_for(lambda: worker._jobs[jid]["state"] != "running")
    assert worker._jobs[jid]["state"] == "error" and "stopped after" in worker._jobs[jid]["error"]
    assert killed and not worker._busy.locked()


def test_a_job_stuck_past_its_time_is_given_up_on(worker, monkeypatch):
    import threading
    monkeypatch.setattr(worker, "GRACE", 0.05)
    monkeypatch.setattr(worker, "KILL_WAIT", 0.05)
    release = threading.Event()
    jid = worker._start("render", lambda d, prog: release.wait(5), "slidesong", 0)  # never reports progress
    job = worker._jobs[jid]
    try:
        _wait_for(lambda: job["state"] != "running")
        assert job["state"] == "error" and job["cancel"] and "stopped after" in job["error"]
        _wait_for(lambda: worker._busy.acquire(blocking=False))  # other jobs can run: the next one takes it
    finally:
        release.set()
    try:
        job["_thread"].join(5)
        assert not job["_thread"].is_alive()
        assert worker._busy.locked()  # the stuck job ending did not let go of the next job's hold
    finally:
        if worker._busy.locked():
            worker._busy.release()
    assert job["state"] == "error"


def test_a_job_given_up_on_has_its_processes_killed_first(worker, monkeypatch):
    import subprocess
    import sys
    import threading
    monkeypatch.setattr(worker, "GRACE", 0.05)
    started = threading.Event()
    procs = []

    def fn(d, prog):  # a render writing to an ffmpeg that no longer reads: stuck, never reporting
        p = worker.render._popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.PIPE)
        procs.append(p)
        started.set()
        p.wait()
    jid = worker._start("render", fn, "slidesong", 0.2)
    assert started.wait(5)
    job = worker._jobs[jid]
    _wait_for(lambda: not worker._busy.locked())
    assert procs[0].poll() is not None and job["state"] == "error"
    job["_thread"].join(5)
    assert not job["_thread"].is_alive()


def test_the_folder_of_a_job_still_running_is_removed_when_it_ends(worker, monkeypatch):
    import threading
    monkeypatch.setattr(worker, "GRACE", 0.05)
    monkeypatch.setattr(worker, "KILL_WAIT", 0.05)
    release = threading.Event()

    def fn(d, prog):
        release.wait(5)
        (d / "out.mp4").write_bytes(b"late")  # still writing there after it was given up on
    jid = worker._start("render", fn, "slidesong", 0)
    job = worker._jobs[jid]
    _wait_for(lambda: job["state"] != "running" and not worker._busy.locked())
    worker.delete(jid, "slidesong")
    assert jid not in worker._jobs and (worker.WORK / jid).exists()  # not under the running thread
    release.set()
    job["_thread"].join(5)
    assert not (worker.WORK / jid).exists()


def test_a_cancelled_job_leaves_no_files(worker):
    import threading
    import time
    started = threading.Event()

    def fn(d, prog):
        (d / "song.mp3").write_bytes(b"x")
        started.set()
        for _ in range(500):
            prog(0.5)
            time.sleep(0.01)
    jid = worker._start("render", fn, "slidesong", 60)
    assert started.wait(5)
    worker.cancel(jid, "slidesong")
    _wait_for(lambda: worker._jobs[jid]["state"] == "cancelled")
    assert not (worker.WORK / jid).exists()
    _wait_for(lambda: not worker._busy.locked())


def test_job_folders_of_an_earlier_run_are_removed_at_start(worker):
    from fastapi.testclient import TestClient
    old = worker.WORK / "0123456789abcdef"
    old.mkdir()
    (old / "in.json").write_text("{}")
    (worker.FRAMES / "v-c1").mkdir(parents=True)
    other = worker.WORK / "not-a-job"
    other.mkdir()
    with TestClient(worker.app):
        pass
    assert not old.exists() and (worker.FRAMES / "v-c1").exists() and other.exists()

def test_analysers_announce_who_they_are(worker, tmp_path, monkeypatch):
    import json as js
    h = worker.health()
    assert h["scorer_info"] == {"kind": "scorer", "name": "aesthetic-v2.5", "version": 4, "script": "score.py",
                                "local_images": True, "credentials": "env",
                                "face_focus": {"blurry": 1.6, "soft": 1.8}}
    assert h["tagger_info"]["local_images"] is True
    assert h["scorer_name"] == "aesthetic-v2.5" and h["tagger_info"]["name"] == h["tagger_model"]
    # another scorer: its own folder and manifest (SCORER_DIR)
    (tmp_path / "analyser.json").write_text(js.dumps({"kind": "scorer", "name": "my-scorer", "version": 1,
                                                      "script": "run.py"}))
    monkeypatch.setattr(worker, "SCORER_DIR", tmp_path)
    h = worker.health()
    assert h["scorer_version"] == 1 and h["scorer_name"] == "my-scorer" and h["scorer_info"]["script"] == "run.py"


def test_a_scorer_without_manifest_is_the_reference_one(worker, tmp_path, monkeypatch):
    (tmp_path / "score.py").write_text("VERSION = 2\n")
    monkeypatch.setattr(worker, "SCORER_DIR", tmp_path)
    assert worker.health()["scorer_info"]["name"] == "aesthetic-v2.5"


def test_the_shipped_manifests_match_their_scripts():
    import json as js
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    sc = js.loads((root / "scorer" / "analyser.json").read_text())
    assert f"VERSION = {sc['version']}" in (root / "scorer" / "score.py").read_text()
    tg = js.loads((root / "tagger" / "analyser.json").read_text())
    assert f"{tg['name']}.pth" in (root / "tagger" / "tag.py").read_text()
    from slidesong import scores
    assert {k: sc[k] for k in ("name", "version", "face_focus")} == scores.REFERENCE


def test_script_warnings_reach_the_worker_log(worker, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(worker, "_venv_python", lambda folder: None)

    class Proc:
        returncode = 0

        def poll(self):
            return 0

    def popen(cmd, stderr=None, **kw):
        stderr.write(b"W0000 mediapipe chatter\nwarning: the original photos are not allowed\n")
        open(cmd[-1], "w").write("")
        return Proc()
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", popen)
    worker._run_script(tmp_path, "score.py", [{"id": "a"}], tmp_path, lambda x: None, "r.json")
    out = capsys.readouterr().out
    assert "score.py: warning: the original photos are not allowed" in out and "mediapipe" not in out


def test_slidesong_sends_the_person_ids_and_leaves_unknown_faces_to_the_worker(monkeypatch):
    from slidesong import immich, insights, scores
    pid = "1c0d9a7e-5b8f-4a2e-9d3c-7f6e5d4c3b2a"
    faces = {"a": [{"boundingBoxX1": 0, "boundingBoxY1": 0, "boundingBoxX2": 50, "boundingBoxY2": 50,
                    "imageWidth": 100, "imageHeight": 100, "person": {"name": "Nico", "id": pid}},
                   {"boundingBoxX1": 50, "boundingBoxY1": 50, "boundingBoxX2": 100, "boundingBoxY2": 100,
                    "imageWidth": 100, "imageHeight": 100, "person": None}]}

    def get(path, id=None, **kw):
        if id not in faces:
            raise immich.httpx.ConnectError("down")
        return faces[id]
    sent, stored, health = [], [], {"scorer": True, "own_immich": True}
    monkeypatch.setattr(immich, "_get", get)
    monkeypatch.setattr(insights, "pull", lambda ids: None)
    monkeypatch.setattr(remote, "available", lambda: health)

    def score(items, progress=None):  # a worker that scores what it is sent, faces or not
        sent.extend(items)
        return [{"id": it["id"], "aesthetic": 5.0, **({"faces": []} if "faces" in it or it["id"] in looked_up else {})}
                for it in items]
    monkeypatch.setattr(remote, "score", score)
    monkeypatch.setattr(scores, "use_scorer", lambda info: None)
    monkeypatch.setattr(scores, "missing", lambda ids: list(ids))
    monkeypatch.setattr(scores, "put", lambda recs: stored.extend(recs))
    monkeypatch.setattr(jobs, "tag_missing", lambda *a, **k: 0)

    def run():
        sent.clear()
        stored.clear()
        for a in ("a", "b"):
            immich._faces_cache.pop(a, None)
        try:
            jobs.score_missing(["a", "b"])
        finally:
            for a in ("a", "b"):
                immich._faces_cache.pop(a, None)
    looked_up = {"b"}
    run()
    assert [f["person_id"] for f in sent[0]["faces"]] == [pid, None]
    assert sent[1] == {"id": "b"}  # Immich did not answer: the worker looks its faces up
    assert [r["id"] for r in stored] == ["a", "b"]
    looked_up = set()  # it did not (an older worker): a record without faces is not kept
    run()
    assert [r["id"] for r in stored] == ["a"]
    del health["own_immich"]  # a worker that cannot look faces up, or too old to say: b is asked again next time
    run()
    assert [it["id"] for it in sent] == ["a"] and [r["id"] for r in stored] == ["a"]


def test_a_worker_without_an_immich_key_leaves_out_photos_of_unknown_faces(worker):
    items = [{"id": "a"}, {"id": "b", "faces": []}]
    assert worker._immich_faces(items) == {"a"} and "faces" not in items[0]
    assert worker.health()["own_immich"] is False


def _fake_script(monkeypatch, worker, lines_for, seen):
    """Popen standing in for an analyser: writes lines_for(items) and keeps the input it was given."""
    monkeypatch.setattr(worker, "_venv_python", lambda folder: None)

    class Proc:
        returncode = 0

        def poll(self):
            return 0

    def popen(cmd, **kw):
        job = json.loads(open(cmd[-2], encoding="utf-8").read())
        seen.append(job)
        with open(cmd[-1], "w") as f:
            for rec in lines_for(job["items"]):
                f.write(json.dumps(rec) + "\n")
        return Proc()
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", popen)


def _prog():
    got = []

    def prog(x):
        got.append(x)
    prog.check = lambda: None
    prog.got = got
    return prog


def test_video_mode_is_fast_or_deep(worker):
    assert worker._video_mode("") == "fast" and worker._video_mode(None) == "fast"
    assert worker._video_mode("deep") == "deep" and worker._video_mode(" fast ") == "fast"
    with pytest.raises(Exception) as e:
        worker._video_mode("slow")
    assert e.value.status_code == 400


def test_fast_sends_the_analyser_what_it_always_did(worker, monkeypatch, tmp_path):
    seen = []
    _fake_script(monkeypatch, worker, lambda items: [{"id": it["id"], "tags": ["x"]} for it in items], seen)
    monkeypatch.setattr(worker, "_immich_assets", lambda ids: pytest.fail("fast asks Immich nothing more"))
    data = [{"id": "a"}, {"id": "v"}]
    worker._analyse(worker.TAGGER_DIR, "tag", "tag.py", data, tmp_path, _prog(), "fast")
    assert seen[0]["items"] == data
    assert json.loads((tmp_path / "result.json").read_text()) == [{"id": "a", "tags": ["x"]},
                                                                   {"id": "v", "tags": ["x"]}]


def _deep_worker(worker, monkeypatch, tmp_path, frames_of, empty=False):
    monkeypatch.setattr(worker, "IMMICH", "http://immich:2283")
    monkeypatch.setattr(worker, "IMMICH_KEY", "k")
    monkeypatch.setattr(worker, "FRAMES", tmp_path / "frames")
    monkeypatch.setattr(worker.shutil, "which", lambda name: "/usr/bin/" + name)
    monkeypatch.setattr(worker, "_immich_assets", lambda ids: {
        "a": {"type": "IMAGE"}, "v": {"type": "VIDEO", "duration": 12000, "checksum": "c1"},
        "s": {"type": "VIDEO", "duration": 600, "checksum": "c2"}, "x": None})

    def frames(self, asset, checksum, times):
        self.used.add(asset)
        got = [(t, f"/frames/{asset}/{t:g}.jpg") for t in frames_of(asset, times)]
        if not got:
            (self.empty if empty else self.unreadable).add(asset)
        return got
    monkeypatch.setattr(worker.videoframes.Extractor, "frames", frames)


def test_deep_expands_videos_into_frames_and_folds_them_back(worker, monkeypatch, tmp_path):
    _deep_worker(worker, monkeypatch, tmp_path, lambda asset, times: times)
    seen = []
    tags = {"a": ["dog"], "v": ["beach"], "v@1": ["beach", "kite"], "v@6": ["kite"], "v@11": ["sea"],
            "s": ["cake"], "x": ["cat"]}
    _fake_script(monkeypatch, worker, lambda items: [{"id": it["id"], "tags": tags[it["id"]]} for it in items], seen)
    data = [{"id": "a"}, {"id": "v"}, {"id": "s"}, {"id": "x"}]
    prog = _prog()
    worker._analyse(worker.TAGGER_DIR, "tag", "tag.py", data, tmp_path, prog, "deep")
    assert [it["id"] for it in seen[0]["items"]] == ["a", "v", "v@1", "v@6", "v@11", "s", "x"]
    assert seen[0]["items"][2] == {"id": "v@1", "image": "/frames/v/1.jpg"}
    assert json.loads((tmp_path / "result.json").read_text()) == [
        {"id": "a", "tags": ["dog"]},
        {"id": "v", "tags": ["beach", "kite"], "video_mode": "deep", "video_frames": 4},
        {"id": "s", "tags": ["cake"], "video_mode": "deep", "video_frames": 1},  # under a second: its preview
        {"id": "x", "tags": ["cat"]}]  # Immich did not say what it is: as in fast
    assert prog.got == [0.15, 0.3]  # each video's frames extracted: the first 30 % of the job


def test_deep_a_video_ffmpeg_cannot_read_falls_back_to_its_preview(worker, monkeypatch, tmp_path, capsys):
    _deep_worker(worker, monkeypatch, tmp_path, lambda asset, times: [])
    seen = []
    _fake_script(monkeypatch, worker, lambda items: [{"id": it["id"], "aesthetic": 5.0, "faces": []}
                                                     for it in items], seen)
    worker._analyse(worker.SCORER_DIR, "score", "score.py", [{"id": "v", "faces": []}], tmp_path, _prog(), "deep")
    assert [it["id"] for it in seen[0]["items"]] == ["v"]
    rec, = json.loads((tmp_path / "result.json").read_text())
    assert rec["video_frames"] == 1 and rec["best_at"] == 0
    assert capsys.readouterr().out.count("warning: video v: ffmpeg could not read it") == 1


def test_deep_falls_back_to_fast_without_the_workers_own_immich_key(worker, monkeypatch, tmp_path, capsys):
    seen = []
    _fake_script(monkeypatch, worker, lambda items: [{"id": it["id"], "tags": []} for it in items], seen)
    monkeypatch.setattr(worker, "_immich_assets", lambda ids: pytest.fail("no key: nothing to ask"))
    worker._analyse(worker.TAGGER_DIR, "tag", "tag.py", [{"id": "v"}], tmp_path, _prog(), "deep")
    assert seen[0]["items"] == [{"id": "v"}]
    assert json.loads((tmp_path / "result.json").read_text()) == [{"id": "v", "tags": []}]
    assert "no Immich key of its own" in capsys.readouterr().out


def test_deep_falls_back_to_fast_with_an_analyser_that_reads_no_local_images(worker, monkeypatch, tmp_path, capsys):
    _deep_worker(worker, monkeypatch, tmp_path, lambda asset, times: times)
    (tmp_path / "analyser.json").write_text(json.dumps({"kind": "tagger", "name": "mine", "script": "run.py"}))
    seen = []
    _fake_script(monkeypatch, worker, lambda items: [{"id": it["id"], "tags": []} for it in items], seen)
    worker._analyse(tmp_path, "tag", "tag.py", [{"id": "v"}], tmp_path, _prog(), "deep")
    assert seen[0]["items"] == [{"id": "v"}] and "local_images" in capsys.readouterr().out


def test_deep_progress_counts_frames_so_a_video_is_still_one_item(worker, monkeypatch, tmp_path):
    _deep_worker(worker, monkeypatch, tmp_path, lambda asset, times: times)
    out = tmp_path / "out.jsonl"

    class Proc:
        returncode = None
        polls = 0

        def poll(self):
            self.polls += 1
            if self.polls == 1:  # half the frames done
                with open(out, "w") as f:
                    f.writelines(json.dumps({"id": i, "tags": []}) + "\n" for i in ("v", "v@1"))
                return None
            with open(out, "w") as f:
                f.writelines(json.dumps({"id": i, "tags": []}) + "\n" for i in ("v", "v@1", "v@6", "v@11"))
            self.returncode = 0
            return 0

    import subprocess
    monkeypatch.setattr(worker, "_venv_python", lambda folder: None)
    monkeypatch.setattr(subprocess, "Popen", lambda cmd, **kw: Proc())
    monkeypatch.setattr(worker.time, "sleep", lambda s: None)
    prog = _prog()
    worker._analyse(worker.TAGGER_DIR, "tag", "tag.py", [{"id": "v"}], tmp_path, prog, "deep")
    # two videos' frames extracted (0..0.3), then half of the 4 analysed images (0.3..1)
    assert prog.got == pytest.approx([0.15, 0.3, 0.3 + 0.7 * 2 / 4])
    assert json.loads((tmp_path / "result.json").read_text())[0]["video_frames"] == 4


def test_deep_needs_ffprobe_too(worker, monkeypatch, capsys):
    monkeypatch.setattr(worker, "IMMICH", "http://immich:2283")
    monkeypatch.setattr(worker, "IMMICH_KEY", "k")
    monkeypatch.setattr(worker.shutil, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    assert not worker._deep_ready({"local_images": True}) and "ffprobe" in capsys.readouterr().out
    import shutil as sh
    monkeypatch.setattr(sh, "which", lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    assert worker.health()["video_deep"] is False


def test_deep_does_not_look_up_items_that_say_they_are_photos(worker, monkeypatch, tmp_path):
    _deep_worker(worker, monkeypatch, tmp_path, lambda asset, times: times)
    asked = []
    monkeypatch.setattr(worker, "_immich_assets", lambda ids: asked.extend(ids) or {})
    worker._video_frames([{"id": "a", "type": "IMAGE"}, {"id": "b", "type": "image"}, {"id": "v", "type": "VIDEO"},
                          {"id": "u"}], _prog())
    assert asked == ["v", "u"]


def test_failed_asset_lookups_are_logged_once(worker, monkeypatch, capsys):
    import httpx
    monkeypatch.setattr(worker, "IMMICH", "http://immich:2283")
    monkeypatch.setattr(worker, "IMMICH_KEY", "k")

    class Resp:
        def __init__(self, status):
            self.status_code = status

        def json(self):
            return {"type": "VIDEO"}

    def answer(path, params):
        if path.endswith("/x"):
            raise httpx.ConnectError("down")
        return Resp(200 if path.endswith("/ok") else 403)
    monkeypatch.setattr(httpx, "Client", type("C", (FakeClient,), {"answer": staticmethod(answer)}))
    out = worker._immich_assets(["ok", "a", "b", "x"])
    assert out["ok"] == {"type": "VIDEO"} and out["a"] is None and out["x"] is None
    log = capsys.readouterr().out
    assert log.count("Immich did not describe 3 of 4 assets") == 1 and "HTTP 403: 2" in log
    assert "ConnectError: 1" in log


def test_deep_a_video_with_no_frame_anywhere_says_so(worker, monkeypatch, tmp_path, capsys):
    _deep_worker(worker, monkeypatch, tmp_path, lambda asset, times: [], empty=True)
    seen = []
    _fake_script(monkeypatch, worker, lambda items: [{"id": it["id"], "tags": []} for it in items], seen)
    worker._analyse(worker.TAGGER_DIR, "tag", "tag.py", [{"id": "v"}], tmp_path, _prog(), "deep")
    log = capsys.readouterr().out
    assert "warning: video v: no frame at the sampled times" in log and "could not read" not in log


def test_a_render_with_an_odd_song_duration_gets_the_default_limit(worker, monkeypatch):
    import asyncio
    from starlette.datastructures import UploadFile
    import io
    started = {}
    monkeypatch.setattr(worker, "_start", lambda kind, fn, client, limit: started.update(limit=limit) or "j")
    for dur in ("NaN", "Infinity", "1e999"):
        song = UploadFile(io.BytesIO(b"x"), filename="song.mp3")
        asyncio.run(worker.post_render('{"song": {"duration": %s}, "assets": {}}' % dur, "preview", song, [],
                                       "slidesong"))
        assert started["limit"] == worker.job_limit("render", seconds=600)


def test_a_job_stopped_for_its_time_says_so_in_the_users_language(worker):
    from slidesong import i18n
    tok = i18n.LANG.set("es")
    try:
        assert i18n.localize(f"GPU computer: {worker._stopped(1800)}") == \
            "el PC de la GPU: parado a los 30 min, lo máximo que puede durar este trabajo"
        assert i18n.localize(worker._stopped(600)) == "parado a los 10 min, lo máximo que puede durar este trabajo"
    finally:
        i18n.LANG.reset(tok)


def test_deep_sets_the_jobs_time_by_its_videos_length(worker, monkeypatch, tmp_path):
    _deep_worker(worker, monkeypatch, tmp_path, lambda asset, times: times)
    prog = _prog()
    limits = []
    prog.set_limit = limits.append
    worker._video_frames([{"id": "a"}, {"id": "v"}, {"id": "s"}, {"id": "x"}], worker._part(prog, 0, 0.3))
    # v: 12 s, 3 frames; s: under a second, its preview only; a and x analysed as in fast
    assert limits == [worker.deep_limit(4, [3, 0])]
    assert worker.deep_limit(1, [30]) > worker.job_limit("tag", 1, deep=True)  # a long video gets more time
    assert worker.deep_limit(500, []) < worker.job_limit("tag", 500, deep=True)  # photos only: as in fast


def test_a_job_given_more_time_is_not_stopped_or_given_up_on(worker, monkeypatch):
    import time
    monkeypatch.setattr(worker, "GRACE", 0.05)

    def fn(d, prog):
        prog.set_limit(30)
        time.sleep(0.3)  # past its first limit and GRACE
        prog(0.5)
        (d / "result.json").write_text("[]")
    jid = worker._start("tag", fn, "photo-library", 0)
    _wait_for(lambda: worker._jobs[jid]["state"] != "running")
    j = worker.job(jid, "photo-library")
    assert j["state"] == "done" and 30 <= j["limit"] <= 31
    _wait_for(lambda: not worker._busy.locked())

    jid = worker._start("tag", lambda d, prog: prog.set_limit(float("inf")) or prog.set_limit(1e12), "slidesong", 5)
    _wait_for(lambda: worker._jobs[jid]["state"] != "running")
    assert worker._jobs[jid]["limit"] == worker.MAX
    _wait_for(lambda: not worker._busy.locked())
