"""Before suggesting, the pool is analysed: a busy GPU worker is waited for, one that is off or has no tagger is not."""
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from slidesong import app as A
from slidesong import insights, jobs, remote, scores, store, suggest

IDS = ["a", "b", "c"]


class Progress:
    def __init__(self):
        self.said, self.warned, self.cancelled = [], [], False

    def __call__(self, x):
        self.check()

    def check(self, _=None):
        if self.cancelled:
            raise remote.Cancelled()

    def where(self, name, remote=False, waiting=False):
        self.said.append((name, remote, waiting))

    def warn(self, text):
        self.warned.append(text)


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A project whose 3 candidate photos lack tags, a worker whose /health the test sets, a clock that does not wait
    and a suggestion that only notes how many photos had their tags by then."""
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    (tmp_path / "proj1").mkdir()
    (tmp_path / "proj1" / "project.json").write_text(json.dumps(
        {"id": "proj1", "title": "t", "people": ["Ana"], "lines": [], "excluded": [], "slots": [{"start": 0, "end": 3}]}))
    got = {"health": None, "tags": {}, "slept": 0.0, "suggested": [], "sent": 0}
    real = time.sleep

    def sleep(s):
        got["slept"] += s
        real(0.001)
    monkeypatch.setattr(jobs.time, "sleep", sleep)
    monkeypatch.setattr(remote, "health", lambda: got["health"]() if callable(got["health"]) else got["health"])
    monkeypatch.setattr(insights, "configured", lambda: False)
    monkeypatch.setattr(jobs, "pool_ids", lambda p: IDS)
    monkeypatch.setattr(jobs, "relearn_later", lambda *a: None)
    monkeypatch.setattr(jobs.immich, "faces", lambda ids, *a: {})
    monkeypatch.setattr(jobs.immich, "asset_meta", lambda *a: {})
    monkeypatch.setattr(jobs.media, "warm_clips", lambda p: None)
    monkeypatch.setattr(scores, "get", lambda ids: {a: got["tags"][a] for a in ids if a in got["tags"]})

    def score_missing(ids, progress=None):
        if remote.available():
            got["sent"] += 1
            got["tags"].update({a: {"tags": []} for a in ids})
    monkeypatch.setattr(jobs, "score_missing", score_missing)
    monkeypatch.setattr(suggest, "suggest", lambda p, progress, fn: got["suggested"].append(len(got["tags"])))
    monkeypatch.setattr(jobs, "prep", {})
    return got


def test_a_busy_worker_is_waited_for(env):
    looks = []

    def health():
        looks.append(1)
        return {"busy": len(looks) < 8, "scorer": True, "tagger": True}
    env["health"] = health
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [3] and env["sent"] == 1  # with every photo analysed
    assert (remote.NAME, True, True) in progress.said and progress.said[-1] != (remote.NAME, True, True)
    assert not progress.warned


def test_the_analysis_already_running_is_waited_for_while_it_keeps_the_worker_busy(env, monkeypatch):
    """The usual case: the people changed a moment ago, and the worker is busy with that very analysis."""
    busy, go = threading.Event(), threading.Event()
    score = jobs.score_missing

    def slow(ids, progress=None):
        busy.set()
        go.wait(10)
        busy.clear()
        score(ids, progress)
    monkeypatch.setattr(jobs, "score_missing", slow)
    env["health"] = lambda: {"busy": busy.is_set(), "scorer": True, "tagger": True}
    jobs.start_prepare("proj1")
    assert busy.wait(5)
    job = threading.Thread(target=jobs.job_suggest("proj1"), args=(Progress(),))
    job.start()
    job.join(0.3)
    assert job.is_alive() and not env["suggested"]
    go.set()
    job.join(10)
    assert env["suggested"] == [3]


def test_waiting_for_a_busy_worker_can_be_cancelled(env):
    env["health"] = {"busy": True, "scorer": True, "tagger": True}
    progress = Progress()
    where = progress.where

    def cancel_when_waiting(name, remote=False, waiting=False):
        where(name, remote, waiting)
        progress.cancelled = waiting
    progress.where = cancel_when_waiting
    with pytest.raises(remote.Cancelled):
        jobs.job_suggest("proj1")(progress)
    assert not env["suggested"]
    env["health"] = None  # the analysis itself goes on in the background: let it end before the next test
    for _ in range(2000):
        if jobs.prep["proj1"]["state"] == "done":
            break
        threading.Event().wait(0.005)


def test_a_worker_that_stays_busy_is_left_after_a_while_and_it_is_said(env):
    env["health"] = {"busy": True, "scorer": True, "tagger": True}
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [0] and env["slept"] >= 600 and len(progress.warned) == 1
    assert progress.said[-1] == (None, False, False)  # the job bar no longer says it is waiting


@pytest.mark.parametrize("health", [None, {"busy": False, "scorer": True, "tagger": False}])
def test_no_worker_or_one_without_a_tagger_is_not_waited_for(env, health):
    env["health"] = health
    jobs.job_suggest("proj1")(Progress())
    assert env["suggested"] and env["slept"] < 5


def test_a_worker_switched_off_during_the_analysis_is_not_waited_for(env):
    looks = []

    def health():
        looks.append(1)
        return {"busy": False, "scorer": True, "tagger": True} if len(looks) == 1 else None
    env["health"] = health
    jobs.job_suggest("proj1")(Progress())
    assert env["suggested"] == [0] and env["slept"] < 15


def test_coverage_tells_a_busy_worker_from_one_that_is_off(env, monkeypatch):
    monkeypatch.setattr(scores, "missing", lambda ids: list(ids))
    monkeypatch.setattr(scores, "untagged", lambda ids: [])
    c = TestClient(A.app)
    seen = {}
    for name, h in {"off": None, "busy": {"busy": True, "scorer": True, "tagger": True},
                    "no tagger": {"busy": False, "scorer": True}}.items():
        env["health"] = h
        r = c.get("/api/projects/proj1/coverage").json()
        seen[name] = (r["worker"], r["busy"], r["can_analyse"])
    assert seen == {"off": (False, False, False), "busy": (True, True, True), "no tagger": (True, False, False)}
