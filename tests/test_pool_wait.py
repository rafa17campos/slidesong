"""Before suggesting, the pool is analysed: a busy GPU worker is waited for, one that is off or has no tagger is not."""
import json
import threading
import time
from types import SimpleNamespace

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


THREAD = jobs.i18n.thread


class Inline:
    """A thread that does its work when it is started, so nothing here depends on which one goes first."""
    def __init__(self, target, **kw):
        self.start = target


@pytest.fixture
def env(tmp_path, monkeypatch):
    """A project whose 3 candidate photos lack tags, a worker whose /health the test sets, an analysis that is over when
    it has been started, a clock that only the sleeps move, and a suggestion that notes how many photos had tags."""
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    (tmp_path / "proj1").mkdir()
    (tmp_path / "proj1" / "project.json").write_text(json.dumps(
        {"id": "proj1", "title": "t", "people": ["Ana"], "lines": [], "excluded": [], "slots": [{"start": 0, "end": 3}]}))
    got = {"health": None, "tags": {}, "slept": 0, "suggested": [], "sent": 0, "unreadable": (), "waiting": []}

    def sleep(s):
        got["slept"] += s
        got["waiting"].append((jobs.prep.get("proj1") or {}).get("waiting"))
    monkeypatch.setattr(jobs, "time", SimpleNamespace(sleep=sleep, time=time.time))
    monkeypatch.setattr(remote, "time", jobs.time)
    monkeypatch.setattr(jobs.i18n, "thread", Inline)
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
        got["waiting"].append(jobs.prep["proj1"]["waiting"])
        got["tags"].update({a: {"tags": []} for a in ids if a not in got["unreadable"]})
    monkeypatch.setattr(jobs, "score_missing", score_missing)
    monkeypatch.setattr(suggest, "suggest", lambda p, progress, fn: got["suggested"].append(len(got["tags"])))
    monkeypatch.setattr(jobs, "prep", {})
    return got


def busy_until(env, when):
    return lambda: {"busy": env["slept"] < when, "scorer": True, "tagger": True}


def test_a_busy_worker_is_waited_for(env):
    env["health"] = busy_until(env, 30)
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [3] and env["sent"] == 1 and not progress.warned  # with every photo analysed
    assert env["waiting"] == [True] * 6 + [False]  # and no longer waiting while it works on them


def test_the_pool_is_analysed_in_the_background(env, monkeypatch):
    """Whoever asks for it goes on at once: the analysis cannot end before it is let go here."""
    go, ran_in, started = threading.Event(), [], []

    def thread(*args, **kw):
        started.append(THREAD(*args, **kw))
        return started[-1]

    def prepare_pool(pid):
        go.wait(10)
        ran_in.append(threading.current_thread())
    monkeypatch.setattr(jobs, "prepare_pool", prepare_pool)
    monkeypatch.setattr(jobs.i18n, "thread", thread)
    jobs.start_prepare("proj1")
    assert jobs.prep["proj1"]["state"] == "running" and not ran_in
    go.set()
    started[0].join(10)
    assert ran_in == started and jobs.prep["proj1"]["state"] == "done"


def test_the_job_bar_says_when_it_waits_for_the_worker(env, monkeypatch):
    progress = Progress()
    jobs.prep["proj1"] = {"state": "running", "waiting": False}
    steps = [{"waiting": True}, {}, {"waiting": False}, {"state": "done"}]
    monkeypatch.setattr(jobs.time, "sleep", lambda s: jobs.prep["proj1"].update(steps.pop(0)))
    jobs.wait_prepare("proj1", progress)
    assert progress.said == [(remote.NAME, True, False), (remote.NAME, True, True), (remote.NAME, True, False)]


@pytest.mark.parametrize("health", [{"busy": True, "scorer": True, "tagger": True}, None])
def test_an_analysis_under_way_is_waited_for(env, monkeypatch, health):
    """The usual case: the people changed a moment ago, and the worker is busy with that very analysis. Also when its
    answer is lost."""
    env["health"] = health
    jobs.prep["proj1"] = {"state": "running", "waiting": False, "waited": 0, "pool": ["Ana", None, None, None, None],
                          "again": False}
    looks = []

    def sleep(s):
        looks.append(s)
        if len(looks) == 5:
            env["tags"].update({a: {"tags": []} for a in IDS})
            jobs.prep["proj1"]["state"] = "done"
    monkeypatch.setattr(jobs.time, "sleep", sleep)
    jobs.job_suggest("proj1")(Progress())
    assert env["suggested"] == [3] and len(looks) == 5 and not env["sent"]


def test_waiting_for_a_busy_worker_can_be_cancelled(env, monkeypatch):
    progress = Progress()
    jobs.prep["proj1"] = {"state": "running", "waiting": True, "waited": 0, "pool": None, "again": False}
    looks = []

    def sleep(s):
        looks.append(s)
        assert len(looks) < 10
        progress.cancelled = len(looks) == 3
    monkeypatch.setattr(jobs.time, "sleep", sleep)
    with pytest.raises(remote.Cancelled):
        jobs.job_suggest("proj1")(progress)
    assert not env["suggested"]


def test_a_worker_that_stays_busy_is_left_after_a_while_and_it_is_said(env):
    env["health"] = {"busy": True, "scorer": True, "tagger": True}
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [0] and env["slept"] == 600 and progress.warned == [NOT_ANALYZED + "3"]
    assert progress.said[-1] == (None, False, False)  # the job bar no longer says it is waiting


def test_a_suggestion_waits_its_ten_minutes_also_for_an_analysis_that_was_already_waiting(env):
    def health():
        if env["slept"] == 300 and not joined:  # its own ten minutes are half gone
            joined.append(1)
            jobs.start_prepare("proj1")
        return {"busy": True, "scorer": True, "tagger": True}
    joined = []
    env["health"] = health
    jobs.start_prepare("proj1")
    assert joined and env["slept"] == 900 and jobs.prep["proj1"]["error"] == jobs.STAYED_BUSY


def test_a_suggestion_made_during_a_long_batch_waits_its_ten_minutes_too(env, monkeypatch):
    """The worker is busy for 590 s, then with a batch of photos (the suggestion comes), then with something else."""
    monkeypatch.setattr(jobs, "pool_ids", lambda p: [f"p{k}" for k in range(1000)])
    score = jobs.score_missing

    def work(chunk, progress=None, insist=False):
        score(chunk, progress, insist)
        jobs.start_prepare("proj1")
        env["slept"] += 1000
    monkeypatch.setattr(jobs, "score_missing", work)
    env["health"] = lambda: {"busy": env["slept"] < 590 or env["slept"] >= 1590, "scorer": True, "tagger": True}
    jobs.start_prepare("proj1")
    assert env["slept"] == 590 + 1000 + 600


def test_the_wait_is_one_for_the_whole_pool_and_the_work_done_does_not_count(env, monkeypatch):
    """Three chunks, the worker taken by something else for 250 s before each: not ten minutes for each of them."""
    ids = [f"p{k}" for k in range(1500)]
    monkeypatch.setattr(jobs, "pool_ids", lambda p: ids)
    free_at = [250]
    score = jobs.score_missing

    def work(chunk, progress=None, insist=False):
        score(chunk, progress, insist)
        env["slept"] += 1000  # analysing takes longer than any wait
        free_at[0] = env["slept"] + 250
    monkeypatch.setattr(jobs, "score_missing", work)
    env["health"] = lambda: busy_until(env, free_at[0])()
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [1000] and progress.warned == [NOT_ANALYZED + "500"]
    assert env["slept"] == 250 + 1000 + 250 + 1000 + 100


def test_a_worker_free_at_the_last_moment_is_used(env):
    env["health"] = busy_until(env, 600)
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
    assert env["suggested"] == [3] and env["slept"] == 25 and not progress.warned
    env["tags"].clear()
    monkeypatch.setattr(jobs, "score_missing", lambda *a, **k: (_ for _ in ()).throw(remote.WorkerTaken()))
    jobs.job_suggest("proj1")(progress)  # but not for ever
    assert env["slept"] == 25 + 600 and progress.warned == [NOT_ANALYZED + "3"]


def test_photos_whose_analysis_fails_are_sent_once_more(env, monkeypatch):
    score, tries = jobs.score_missing, []

    def fails_once(ids, progress=None, insist=False):
        tries.append(1)
        if len(tries) > 1:
            score(ids, progress, insist)
    monkeypatch.setattr(jobs, "score_missing", fails_once)
    env["health"] = {"busy": False, "scorer": True, "tagger": True}
    progress = Progress()
    jobs.job_suggest("proj1")(progress)
    assert env["suggested"] == [3] and len(tries) == 2 and not progress.warned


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
    assert (remote.NAME, True, True) in progress.said and env["slept"] == 30 and env["suggested"]
    assert not progress.warned  # it never has tags to give: the page asks about it before


def test_the_analysis_starts_over_only_if_the_filters_changed(env, monkeypatch):
    env["health"] = {"busy": False, "scorer": True, "tagger": True}

    def run(**change):
        pools = []

        def pool_ids(p):
            pools.append(p["people"])
            if len(pools) == 1:  # meanwhile, the project changes and a suggestion is asked for
                store.update("proj1", lambda p: p.update(change))
                jobs.start_prepare("proj1")
            return IDS
        monkeypatch.setattr(jobs, "pool_ids", pool_ids)
        jobs.start_prepare("proj1")
        assert jobs.prep["proj1"]["state"] == "done"
        return pools
    assert run(theme="beach") == [["Ana"]]
    assert run(people=["Eva"]) == [["Ana"], ["Eva"]]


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


@pytest.mark.parametrize("online", [True, False])
def test_coverage_asks_the_app_that_keeps_the_analysis_when_there_is_no_worker_here(env, monkeypatch, online):
    monkeypatch.setattr(scores, "missing", lambda ids: list(ids))
    monkeypatch.setattr(scores, "untagged", lambda ids: [])
    monkeypatch.setattr(insights, "configured", lambda: True)
    monkeypatch.setattr(insights, "pull", lambda ids: None)
    monkeypatch.setattr(insights, "status", lambda: {"workerOnline": online})
    r = TestClient(A.app).get("/api/projects/proj1/coverage").json()
    assert (r["worker"], r["busy"], r["can_analyse"], r["configured"], r["pending"]) == (online, False, online, True, 3)
