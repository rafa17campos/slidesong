"""Before suggesting, the pool is analysed: a busy GPU worker is waited for, one that is off or has no tagger is not."""
import json
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from slidesong import app as A
from slidesong import insights, jobs, remote, scores, store, suggest

IDS = ["a", "b", "c"]
NOT_ANALYZED = ("Photos it could choose from that are not analyzed yet, so they have no sensitive photo warning nor "
                "quality scores: ")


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
    got = {"health": None, "tags": {}, "slept": 0.0, "suggested": [], "sent": 0, "unreadable": ()}
    real = time.sleep

    def sleep(s):
        got["slept"] += s
        real(0.001)
    monkeypatch.setattr(jobs.time, "sleep", sleep)
    monkeypatch.setattr(jobs, "_now", lambda: got["slept"])
    monkeypatch.setattr(remote, "URL", "http://gpu.test")
    monkeypatch.setattr(remote, "TOKEN", "t")
    monkeypatch.setattr(remote, "analyses", True)
    monkeypatch.setattr(remote, "health", lambda: got["health"]() if callable(got["health"]) else got["health"])
    monkeypatch.setattr(insights, "configured", lambda: False)
    monkeypatch.setattr(jobs, "pool_ids", lambda p: IDS)
    monkeypatch.setattr(jobs, "relearn_later", lambda *a: None)
    monkeypatch.setattr(jobs.immich, "faces", lambda ids, *a: {})
    monkeypatch.setattr(jobs.immich, "asset_meta", lambda *a: {})
    monkeypatch.setattr(jobs.media, "warm_clips", lambda p: None)
    monkeypatch.setattr(scores, "get", lambda ids: {a: got["tags"][a] for a in ids if a in got["tags"]})

    def score_missing(ids, progress=None, insist=False):
        if not remote.available():
            if insist:
                raise remote.WorkerTaken()
            return
        got["sent"] += 1
        got["tags"].update({a: {"tags": []} for a in ids if a not in got["unreadable"]})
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

    def slow(ids, progress=None, insist=False):
        busy.set()
        go.wait(10)
        busy.clear()
        score(ids, progress, insist)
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


def test_an_analysis_under_way_is_waited_for_even_if_the_first_answer_is_lost(env):
    looks = []

    def health():
        looks.append(1)
        return None if threading.current_thread() is job else {"busy": env["slept"] < 60, "scorer": True, "tagger": True}
    env["health"] = health
    job = threading.Thread(target=jobs.job_suggest("proj1"), args=(Progress(),))
    jobs.start_prepare("proj1")
    job.start()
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
    assert env["suggested"] == [0] and 600 <= env["slept"] < 620 and progress.warned == [NOT_ANALYZED + "3"]
    assert progress.said[-1] == (None, False, False)  # the job bar no longer says it is waiting


def test_a_suggestion_waits_ten_minutes_at_most_also_for_an_analysis_that_was_already_waiting(env):
    env["health"] = {"busy": True, "scorer": True, "tagger": True}
    jobs.start_prepare("proj1")
    while env["slept"] < 300:  # its own ten minutes are half gone
        threading.Event().wait(0.001)
    came = env["slept"]
    jobs.job_suggest("proj1")(Progress())
    assert 590 <= env["slept"] - came < 630 and env["suggested"] == [0]


def test_the_wait_is_one_for_the_whole_pool_and_the_work_done_does_not_count(env, monkeypatch):
    """Three chunks, the worker taken by something else for 250 s before each: not ten minutes for each of them."""
    ids = [f"p{k}" for k in range(1500)]
    monkeypatch.setattr(jobs, "pool_ids", lambda p: ids)
    free_at = [250.0]
    score = jobs.score_missing

    def work(chunk, progress=None, insist=False):
        score(chunk, progress, insist)
        env["slept"] += 1000  # analysing takes longer than any wait
        free_at[0] = env["slept"] + 250
    monkeypatch.setattr(jobs, "score_missing", work)
    env["health"] = lambda: {"busy": env["slept"] < free_at[0], "scorer": True, "tagger": True}
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [1000] and progress.warned == [NOT_ANALYZED + "500"]  # 250 + 250 + the 100 left
    assert 2600 <= env["slept"] < 2640


def test_a_worker_free_at_the_last_moment_is_used(env):
    env["health"] = lambda: {"busy": env["slept"] < 601, "scorer": True, "tagger": True}
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [3] and not progress.warned


def test_a_worker_taken_just_before_the_photos_are_sent_is_waited_for(env, monkeypatch):
    score, tries = jobs.score_missing, []

    def taken(ids, progress=None, insist=False):
        tries.append(1)
        if len(tries) < 6:  # /health said it was free, each time
            assert insist
            raise remote.WorkerTaken()
        score(ids, progress, insist)
    monkeypatch.setattr(jobs, "score_missing", taken)
    env["health"] = {"busy": False, "scorer": True, "tagger": True}
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [3] and not progress.warned
    env["tags"].clear()
    monkeypatch.setattr(jobs, "score_missing", lambda *a, **k: (_ for _ in ()).throw(remote.WorkerTaken()))
    came = env["slept"]
    jobs.job_suggest("proj1")(progress)  # but not for ever
    assert env["slept"] - came < 620 and progress.warned == [NOT_ANALYZED + "3"]


def test_a_photo_that_cannot_be_analysed_does_not_hold_the_rest(env, monkeypatch):
    env["health"] = {"busy": False, "scorer": True, "tagger": True}
    env["unreadable"] = ("b",)
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["sent"] == 1 and env["slept"] < 5 and progress.warned == [NOT_ANALYZED + "1"]
    jobs.job_suggest("proj1")(progress)  # nothing comes of it: one more go, then on
    assert env["sent"] == 3 and env["slept"] < 10


def test_a_lost_answer_is_not_a_worker_switched_off(env):
    looks = []

    def health():
        looks.append(1)
        return None if len(looks) == 2 else {"busy": False, "scorer": True, "tagger": True}
    env["health"] = health
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [3] and not progress.warned


def test_a_busy_worker_without_a_tagger_is_waited_for_to_get_the_quality_scores(env, monkeypatch):
    env["health"] = lambda: {"busy": env["slept"] < 30, "scorer": True, "tagger": False}
    monkeypatch.setattr(remote, "analyses", False)
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert (remote.NAME, True, True) in progress.said and 30 <= env["slept"] < 40 and env["suggested"]
    assert not progress.warned  # it never has tags to give: the page asks about it before


def test_the_analysis_starts_over_only_if_the_filters_changed(env, monkeypatch):
    pools, go = [], threading.Event()

    def pool_ids(p):
        pools.append(p["people"])
        go.wait(10)
        return IDS
    monkeypatch.setattr(jobs, "pool_ids", pool_ids)
    env["health"] = {"busy": False, "scorer": True, "tagger": True}

    def run(change):
        pools.clear()
        go.clear()
        jobs.start_prepare("proj1")
        while not pools:
            threading.Event().wait(0.001)
        change()
        jobs.start_prepare("proj1")
        go.set()
        jobs.wait_prepare("proj1", Progress())
        return list(pools)
    assert run(lambda: store.update("proj1", lambda p: p.update(theme="beach"))) == [["Ana"]]
    assert run(lambda: store.update("proj1", lambda p: p.update(people=["Eva"]))) == [["Ana"], ["Eva"]]


@pytest.mark.parametrize("health", [None, {"busy": False, "scorer": True, "tagger": False},
                                    {"busy": False, "scorer": False, "tagger": True}])
def test_no_worker_or_one_that_cannot_analyse_photos_is_not_waited_for(env, monkeypatch, health):
    env["health"] = health
    monkeypatch.setattr(remote, "analyses", health is None)
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] and env["slept"] < 5
    assert progress.warned == ([NOT_ANALYZED + "3"] if health is None else [])


def test_a_worker_switched_off_during_the_analysis_is_not_waited_for(env):
    looks = []

    def health():
        looks.append(1)
        return {"busy": False, "scorer": True, "tagger": True} if len(looks) == 1 else None
    env["health"] = health
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [0] and env["slept"] < 15 and progress.warned == [NOT_ANALYZED + "3"]


def test_without_photo_analysis_nothing_is_said(env, monkeypatch):
    monkeypatch.setattr(remote, "URL", "")
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [0] and not progress.warned


def test_without_filters_the_photos_chosen_are_the_ones_that_count(env, monkeypatch):
    monkeypatch.setattr(jobs, "pool_ids", lambda p: [])
    monkeypatch.setattr(suggest, "suggest", lambda p, *a: p["slots"][0].update(asset="a", alts=[], why={}))
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert progress.warned == [NOT_ANALYZED + "1"]


def test_a_suggestion_is_not_lost_when_the_photos_left_cannot_be_counted(env, monkeypatch):
    def pool_ids(p):  # Immich stopped answering after the photos were chosen
        assert store.load("proj1")["slots"][0]["asset"] == "a"  # saved by then
        raise httpx.ConnectError("off")
    monkeypatch.setattr(jobs, "pool_ids", pool_ids)
    monkeypatch.setattr(suggest, "suggest", lambda p, *a: p["slots"][0].update(asset="a", alts=[], why={}))
    jobs.job_suggest("proj1")(Progress())
    assert store.load("proj1")["slots"][0]["asset"] == "a"


@pytest.mark.parametrize("stage", ["look", "scorer", "tagger"])
def test_who_can_wait_is_told_that_the_worker_is_taken(monkeypatch, stage):
    """The real score_missing: taken before it is sent anything, or by the time it gets the scores or the tags asked."""
    monkeypatch.setattr(insights, "pull", lambda ids: None)
    monkeypatch.setattr(remote, "available", lambda: None if stage == "look" else {"scorer": True, "tagger": True, "own_immich": True})
    monkeypatch.setattr(scores, "use_scorer", lambda info: None)
    monkeypatch.setattr(scores, "missing", lambda ids: [] if stage == "tagger" else list(ids))
    monkeypatch.setattr(scores, "untagged", lambda ids: list(ids))
    monkeypatch.setattr(jobs.immich, "faces", lambda ids: {})
    monkeypatch.setattr(remote, "URL", "http://gpu.test")
    monkeypatch.setattr(remote.httpx, "post", lambda url, **k: httpx.Response(
        409, json={"detail": "the worker is busy with another job"}))
    with pytest.raises(remote.WorkerTaken):
        jobs.score_missing(["a"], insist=True)
    assert jobs.score_missing(["a"]) == 0  # the suggestion itself goes on


def test_coverage_tells_a_busy_worker_from_one_that_is_off(env, monkeypatch):
    monkeypatch.setattr(scores, "missing", lambda ids: list(ids))
    monkeypatch.setattr(scores, "untagged", lambda ids: [])
    c = TestClient(A.app)
    seen = {}
    for name, h in {"off": None, "busy": {"busy": True, "scorer": True, "tagger": True},
                    "no tagger": {"busy": False, "scorer": True}, "no scorer": {"busy": False, "tagger": True}}.items():
        env["health"] = h
        r = c.get("/api/projects/proj1/coverage").json()
        seen[name] = (r["worker"], r["busy"], r["can_analyse"])
    assert seen == {"off": (False, False, False), "busy": (True, True, True), "no tagger": (True, False, False),
                    "no scorer": (True, False, False)}
