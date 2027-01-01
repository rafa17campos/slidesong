"""Whether the last video is up to date, when what changed is the text or the times of its subtitles."""
import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from slidesong import analyze, app, jobs, lyrics_llm, planning, remote, store

PID = "proj1"
SLOTS = [{"asset": "a", "start": 0, "end": 5}, {"asset": "b", "start": 5, "end": 10}]


def hash_of_before(p):
    """The fingerprint videos were stored with before this: which lines had a subtitle, not what they said."""
    state = {k: p.get(k) for k in planning.VIDEO_KEYS}
    state["shots"] = [(s.get("asset"), s.get("clip_start"), s.get("start"), s.get("end")) for s in p["slots"]]
    state["subs"] = [bool(line.get("sub")) for line in p["lines"]]
    return hashlib.sha1(json.dumps(state, sort_keys=True, default=str).encode()).hexdigest()[:16]


@pytest.fixture
def video(tmp_path, monkeypatch):
    """video(hash function, subtitles) makes a project with a video; analyse(text, start) analyses its song again."""
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    monkeypatch.setattr(remote, "wait_free", lambda *a, **k: None)
    monkeypatch.setattr(lyrics_llm, "annotate", lambda texts, *a: [None] * len(texts))
    monkeypatch.setattr(analyze, "duration", lambda s: 10.0)
    monkeypatch.setattr(analyze, "beats", lambda s: (120.0, [0.0, 5.0]))
    monkeypatch.setattr(analyze, "transcribe", lambda *a: [])
    monkeypatch.setattr(analyze, "audio_features", lambda *a: {})
    monkeypatch.setattr(analyze, "plan_slots", lambda *a: [{"start": s["start"], "end": s["end"]} for s in SLOTS])

    def make(hash_with, subtitles="all"):
        p = {"id": PID, "title": "x", "lyrics": "uno", "subtitles": subtitles, "transition_overrides": {}, "title_overlay": "",
             "song": {"file": "song.mp3", "duration": 10.0}, "slots": [dict(s) for s in SLOTS],
             "lines": [{"text": "uno", "start": 1.0, "end": 3.0, "sub": False}]}
        p["renders"] = [{"file": "a.mp4", "vhash": hash_with(p)}]
        (tmp_path / PID).mkdir()
        (tmp_path / PID / "project.json").write_text(json.dumps(p))

    def analyse(text, start):
        monkeypatch.setattr(analyze, "align", lambda *a: [{"text": text, "start": start, "end": start + 2.0, "sub": False}])
        progress = lambda x: None
        progress.where = lambda *a, **k: None
        jobs.job_analyze(PID)(progress)
    make.analyse = analyse
    return make


def outdated():
    """As the page does it (isStale in lib/jobs.ts)."""
    p = TestClient(app.app).get(f"/api/projects/{PID}").json()
    return p["renders"][0]["vhash"] != p["video_hash"]


@pytest.mark.parametrize("made", [planning.video_hash, hash_of_before], ids=["new", "old"])
def test_other_subtitles_make_the_video_outdated(video, made):
    video(made)
    assert not outdated()  # also the videos made before the hash knew the subtitles
    video.analyse("uno", 1.0)
    assert not outdated()  # analysed again, with the same result
    video.analyse("one", 1.0)
    assert outdated()
    video.analyse("uno", 1.0)
    assert not outdated()
    video.analyse("uno", 1.5)
    assert outdated()


@pytest.mark.parametrize("made", [planning.video_hash, hash_of_before], ids=["new", "old"])
def test_the_song_uploaded_again_with_other_subtitles_makes_the_video_outdated(video, made):
    """The upload leaves the project without lines nor shots until the next analysis."""
    def upload():
        r = TestClient(app.app).post(f"/api/projects/{PID}/song", files={"file": ("song.mp3", b"ID3 the same song")})
        assert r.status_code == 200 and not store.load(PID)["lines"]
    video(made)
    upload()
    video.analyse("uno", 1.0)
    assert not outdated()  # the same song and lyrics: the same video
    upload()
    video.analyse("one", 1.0)
    assert outdated()


def test_an_edit_answers_with_the_hash_the_last_video_is_compared_with(video, monkeypatch):
    """The reply of an edit replaces the page's hash: an edit undone by hand leaves the video up to date."""
    monkeypatch.setattr(planning, "ensure_plan", lambda pid: {**store.load(pid), "plan": {"shots": [], "boundaries": []}})
    video(hash_of_before)
    vhash = store.load(PID)["renders"][0]["vhash"]
    assert planning.plan_reply(PID)["video_hash"] == vhash
    store.update(PID, lambda p: p.update(motion="calm"))
    assert planning.plan_reply(PID)["video_hash"] != vhash


@pytest.mark.parametrize("made", [planning.video_hash, hash_of_before], ids=["new", "old"])
def test_lyrics_that_are_not_shown_do_not_count(video, made):
    video(made, subtitles="off")
    video.analyse("one", 2.0)
    assert not outdated()


def test_a_video_already_outdated_stays_so(video):
    video(lambda p: hash_of_before({**p, "title_overlay": "Summer"}))
    assert outdated()
    video.analyse("uno", 1.0)
    assert outdated()
