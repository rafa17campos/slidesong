"""The worker's client: a job that goes wrong on the worker never leaves Slidesong waiting or failing for good."""
import httpx
import pytest

from slidesong import jobs, remote


@pytest.fixture
def worker(monkeypatch):
    """A worker answering `states` to /jobs/{id} one after another (an httpx.Response or a dict); the calls made."""
    monkeypatch.setattr(remote, "URL", "http://gpu:8097")
    monkeypatch.setattr(remote, "TOKEN", "t")
    monkeypatch.setattr(remote.time, "sleep", lambda s: None)
    calls = []
    states = []

    def get(url, **kw):
        calls.append(("GET", url))
        s = states.pop(0) if len(states) > 1 else states[0]
        return s if isinstance(s, httpx.Response) else httpx.Response(200, json=s)

    def post(url, **kw):
        calls.append(("POST", url))
        return httpx.Response(200, json={"id": "j1"})

    def delete(url, **kw):
        calls.append(("DELETE", url))
        return httpx.Response(200, json={"ok": True})
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(httpx, "delete", delete)
    return states, calls


def test_a_job_the_worker_no_longer_knows_falls_back_here(worker):
    states, calls = worker
    states.append(httpx.Response(404, json={"detail": "Not Found"}))
    with pytest.raises(remote.WorkerGone):
        remote.tag([{"id": "a"}])
    assert ("DELETE", "http://gpu:8097/jobs/j1") in calls


def test_a_passing_proxy_error_does_not_abort_the_job(worker, monkeypatch):
    states, calls = worker
    states.extend([{"state": "running", "progress": 0.1}, httpx.Response(502, text="Bad Gateway"),
                   httpx.Response(200, text="<html>maintenance</html>"), {"state": "running", "progress": 0.5},
                   {"state": "done", "progress": 1.0}])
    monkeypatch.setattr(httpx, "stream", lambda method, url, **kw: _Result([{"id": "a", "tags": []}]))
    assert remote.tag([{"id": "a"}]) == [{"id": "a", "tags": []}]
    assert ("POST", "http://gpu:8097/jobs/j1/cancel") not in calls


def test_a_worker_answering_errors_for_good_is_given_up_and_its_job_cancelled(worker):
    states, calls = worker
    states.append(httpx.Response(503, json={"detail": "down for a moment"}))
    with pytest.raises(remote.WorkerGone, match="down for a moment"):
        remote.tag([{"id": "a"}])
    assert len([c for c in calls if c[0] == "GET"]) == remote.MAX_MISSES + 1
    assert ("POST", "http://gpu:8097/jobs/j1/cancel") in calls and calls[-1][0] == "DELETE"


def test_a_refused_poll_cancels_the_job_unless_the_worker_does_not_know_it(worker):
    states, calls = worker
    states.append(httpx.Response(403, text="Forbidden"))
    with pytest.raises(remote.WorkerGone, match="lost the job"):
        remote.tag([{"id": "a"}])
    assert ("POST", "http://gpu:8097/jobs/j1/cancel") in calls
    calls.clear()
    states[:] = [httpx.Response(401, json={"detail": "Unauthorized"})]
    with pytest.raises(remote.WorkerGone):
        remote.tag([{"id": "a"}])
    assert [c for c in calls if c[0] == "GET"] == [("GET", "http://gpu:8097/jobs/j1")]
    assert ("POST", "http://gpu:8097/jobs/j1/cancel") not in calls


class _Result:
    """httpx.stream standing in for the worker's result."""

    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def raise_for_status(self):
        pass

    def iter_bytes(self, size):
        import json
        yield json.dumps(self.body).encode()


def test_a_result_that_is_too_big_is_not_kept(worker, monkeypatch):
    states, calls = worker
    states.append({"state": "done"})
    monkeypatch.setattr(remote, "MAX_JSON", 10)
    monkeypatch.setattr(httpx, "stream", lambda method, url, **kw: _Result([{"id": "a", "tags": []}]))
    with pytest.raises(remote.WorkerGone, match="too big"):
        remote.tag([{"id": "a"}])


def test_the_client_waits_as_long_as_the_worker_gives_the_job(worker, monkeypatch):
    states, calls = worker
    states.extend([{"state": "running", "progress": 0.1, "limit": 20000}] * 4 + [{"state": "done"}])
    clock = [0.0]

    def monotonic():
        clock[0] += 600
        return clock[0]
    monkeypatch.setattr(remote.time, "monotonic", monotonic)
    monkeypatch.setattr(httpx, "stream", lambda method, url, **kw: _Result([]))
    assert remote.tag([{"id": "a"}]) == []  # its own limit (1810 s) long past: the worker's 20000 s count
    assert ("POST", "http://gpu:8097/jobs/j1/cancel") not in calls
    states[:] = [{"state": "running", "limit": "NaN"}]
    with pytest.raises(remote.WorkerGone, match="too long"):
        remote.tag([{"id": "a"}])


def test_a_failed_job_is_deleted_on_the_worker(worker):
    states, calls = worker
    states.append({"state": "error", "error": "tag.py failed", "progress": 0.2})
    with pytest.raises(remote.JobFailed, match="tag.py failed"):
        remote.tag([{"id": "a"}])
    assert calls[-1] == ("DELETE", "http://gpu:8097/jobs/j1")


def test_a_job_past_its_time_is_cancelled_and_falls_back_here(worker, monkeypatch):
    states, calls = worker
    states.append({"state": "running", "progress": 0.1})
    clock = [0.0]

    def monotonic():
        clock[0] += 600
        return clock[0]
    monkeypatch.setattr(remote.time, "monotonic", monotonic)
    with pytest.raises(remote.WorkerGone, match="too long"):
        remote.score([{"id": "a"}])
    assert ("POST", "http://gpu:8097/jobs/j1/cancel") in calls and calls[-1][0] == "DELETE"
    n = len([c for c in calls if c[0] == "GET"])
    limit = remote.job_limit("score", 1) + remote.WAIT_SLACK
    assert limit / 600 - 2 <= n <= limit / 600 + 1  # it waited about the limit, not for ever


def test_a_worker_that_cannot_be_reached_falls_back_here(worker, monkeypatch):
    def down(url, **kw):
        raise httpx.ConnectError("refused")
    monkeypatch.setattr(httpx, "post", down)
    with pytest.raises(remote.WorkerGone):
        remote.score([{"id": "a"}])


def test_limits_grow_with_the_work():
    assert remote.job_limit("score", 500) > remote.job_limit("score", 10) >= remote.JOB_BASE
    assert remote.job_limit("tag", 10, deep=True) > remote.job_limit("tag", 10)
    assert remote.job_limit("render", seconds=240) > remote.job_limit("render", seconds=60)


def test_limits_of_odd_client_values_are_finite_and_capped():
    import json
    from slidesong import limits
    for d in ("NaN", "Infinity", "-Infinity", '"x"', "null", "[1]", "0"):
        p = json.loads('{"song": {"duration": %s}}' % d)
        assert limits.song_limit("render", p) == limits.job_limit("render", seconds=limits.SONG)
    assert limits.song_limit("render", {"song": "x"}) == limits.song_limit("render", {})
    assert limits.job_limit("render", seconds=1e300) == limits.MAX
    assert limits.job_limit("tag", float("inf"), deep=True) == limits.JOB_BASE
    assert limits.job_limit("score", 10 ** 9) == limits.MAX
    assert limits.WAIT_SLACK > limits.GRACE  # the worker always ends a job before its client gives up on it


def test_an_analyser_that_fails_does_not_fail_the_suggestion(monkeypatch, capsys):
    from slidesong import insights, scores

    def fail(items, progress=None):
        raise remote.JobFailed("GPU computer: score.py failed")
    monkeypatch.setattr(insights, "pull", lambda ids: None)
    monkeypatch.setattr(remote, "available", lambda: {"scorer": True, "tagger": True, "own_immich": True})
    monkeypatch.setattr(remote, "score", fail)
    monkeypatch.setattr(remote, "tag", fail)
    monkeypatch.setattr(scores, "use_scorer", lambda info: None)
    monkeypatch.setattr(scores, "missing", lambda ids: list(ids))
    monkeypatch.setattr(scores, "untagged", lambda ids: list(ids))
    monkeypatch.setattr(jobs.immich, "faces", lambda ids: {})
    assert jobs.score_missing(["a", "b"]) == 0
    out = capsys.readouterr().out
    assert "scorer: GPU computer: score.py failed" in out and "tagger:" in out
