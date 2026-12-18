import httpx
import pytest

from slidesong import insights, scores


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(scores, "DB", tmp_path / "scores.sqlite")
    monkeypatch.setattr(scores, "ACTIVE", tmp_path / "scorer.json")
    monkeypatch.setattr(scores, "_active", {"mtime": None, "info": scores.REFERENCE})
    monkeypatch.setattr(insights, "URL", "http://library")
    monkeypatch.setattr(insights, "TOKEN", "lib_t")
    monkeypatch.setattr(insights, "_warned", [0.0])
    monkeypatch.setattr(insights, "_reasked", {})
    calls = []

    def answer(status=200, body=None, exc=None):
        def post(url, **kw):
            calls.append((url, kw))
            if exc:
                raise exc
            return httpx.Response(status, json=body, request=httpx.Request("POST", url))
        monkeypatch.setattr(httpx, "post", post)
    return answer, calls


def rec(aesthetic, tags, v=None):
    return {"record": {"aesthetic": aesthetic, "tags": tags}, "scorerVersion": v or scores.VERSION, "updatedAt": "x"}


def test_records_are_used_as_this_apps_own(service):
    answer, calls = service
    answer(body={"items": {"a": rec(5.0, ["dog"]), "b": rec(4.0, ["lawn"])}, "missing": [], "queued": 0})
    assert insights.pull(["a", "b"]) == 0
    url, kw = calls[0]
    assert url == "http://library/api/gallery/insights/lookup" and 1.5 < kw["timeout"] <= 2.0
    assert kw["headers"] == {"Authorization": "Bearer lib_t"}
    assert kw["json"] == {"assetIds": ["a", "b"]}
    assert scores.get(["a", "b"])["a"]["tags"] == ["dog"]


def test_partial_answer_leaves_the_rest_to_the_usual_way(service):
    answer, _ = service
    answer(body={"items": {"a": rec(5.0, ["dog"]), "b": rec(4.0, [], v=1)}, "missing": ["c"], "queued": 1})
    assert insights.pull(["a", "b", "c"]) == 2  # b: an older scorer version counts as missing
    assert set(scores.get(["a", "b", "c"])) == {"a"}


def test_photos_already_analysed_here_are_not_asked(service):
    answer, calls = service
    scores.put([{"id": "a", "aesthetic": 1.0, "tags": []}])
    answer(body={"items": {}, "missing": ["b"], "queued": 1})
    insights.pull(["a", "b"])
    assert calls[0][1]["json"]["assetIds"] == ["b"]


def test_the_two_seconds_are_for_all_the_chunks(service, monkeypatch, capsys):
    answer, calls = service
    answer(body={"items": {}, "missing": [], "queued": 0})
    clock = [100.0]
    monkeypatch.setattr(insights.time, "monotonic", lambda: clock[0])
    real = httpx.post

    def slow(url, **kw):  # each chunk takes 1.5 s
        clock[0] += 1.5
        return real(url, **kw)
    monkeypatch.setattr(httpx, "post", slow)
    assert insights.pull([f"id{k}" for k in range(9000)]) is None
    assert [c[1]["timeout"] for c in calls] == [2.0, 0.5]  # the third chunk is not even asked
    assert "TimeoutException" in capsys.readouterr().out


def test_big_requests_go_in_chunks(service):
    answer, calls = service
    answer(body={"items": {}, "missing": [], "queued": 0})
    insights.pull([f"id{k}" for k in range(3001)])
    assert [len(c[1]["json"]["assetIds"]) for c in calls] == [3000, 1]


@pytest.mark.parametrize("kind", ["timeout", "401", "500", "bad json"])
def test_any_failure_means_the_usual_way(service, kind, capsys):
    answer, _ = service
    if kind == "timeout":
        answer(exc=httpx.ReadTimeout("slow"))
    elif kind == "bad json":
        answer(body=["not", "a", "dict"])
    else:
        answer(status=int(kind), body={"detail": "no"})
    assert insights.pull(["a"]) is None
    assert insights.pull(["a"]) is None
    assert capsys.readouterr().out.count("unavailable") == 1  # one warning a minute, not one per call


def test_without_configuration_nothing_is_asked(service, monkeypatch):
    answer, calls = service
    monkeypatch.setattr(insights, "URL", "")
    assert insights.pull(["a"]) is None and insights.status() is None and calls == []


def test_status(service, monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda url, **kw: httpx.Response(
        200, json={"workerOnline": True, "queued": 3, "processing": 1}, request=httpx.Request("GET", url)))
    assert insights.status() == {"workerOnline": True, "queued": 3, "processing": 1}


def test_records_of_another_scorer_are_not_taken(service):
    answer, _ = service
    answer(body={"items": {"a": {**rec(5.0, ["dog"]), "scorerName": "other-scorer"}, "b": rec(4.0, ["cat"])},
                  "missing": [], "queued": 0})
    assert insights.pull(["a", "b"]) == 1 and set(scores.get(["a", "b"])) == {"b"}


def test_videos_with_a_preview_record_are_asked_again_for_the_frame_by_frame_one(service, monkeypatch):
    from slidesong import immich
    answer, calls = service
    monkeypatch.setattr(immich, "_info", {"clip": {"type": "VIDEO"}, "gone": {"type": "VIDEO"},
                                          "photo": {"type": "IMAGE"}, "done": {"type": "VIDEO"}})
    scores.put([{"id": "clip", "aesthetic": 1.0, "tags": []}, {"id": "gone", "aesthetic": 1.0, "tags": []},
                {"id": "photo", "aesthetic": 1.0, "tags": []},
                {"id": "done", "aesthetic": 2.0, "tags": [], "video_mode": "deep", "best_at": 6}])
    deep = {"record": {"aesthetic": 3.0, "tags": ["cat"], "video_mode": "deep", "best_at": 11},
            "scorerVersion": scores.VERSION, "updatedAt": "x"}
    answer(body={"items": {"clip": deep}, "missing": ["gone"], "queued": 1})
    assert insights.pull(["clip", "gone", "photo", "done"]) == 0  # "gone" keeps its preview record: nothing lacks
    assert calls[0][1]["json"]["assetIds"] == ["clip", "gone"]
    got = scores.get(["clip", "gone"])
    assert got["clip"]["best_at"] == 11 and got["clip"]["tags"] == ["cat"]
    assert got["gone"]["aesthetic"] == 1.0


def test_a_video_the_other_app_lacks_is_not_asked_again_on_every_call(service, monkeypatch):
    from slidesong import immich
    answer, calls = service
    monkeypatch.setattr(immich, "_info", {"clip": {"type": "VIDEO"}})
    scores.put([{"id": "clip", "aesthetic": 1.0, "tags": []}])
    answer(body={"items": {}, "missing": ["clip"], "queued": 1})
    insights.pull(["clip"])
    insights.pull(["clip"])
    assert len(calls) == 1
    insights._reasked["clip"] -= insights.REASK
    insights.pull(["clip"])
    assert len(calls) == 2
