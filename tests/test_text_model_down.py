"""Immich's machine learning off or not answering: photos are chosen without comparing them with the lyrics, and the
user is told. Nothing is learned from that."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import numpy as np
import pytest

from slidesong import i18n, immich, insight, learn, scores, suggest

N = 12


@pytest.fixture
def library(monkeypatch):
    """N photos with vectors, one a day, and a switch to turn the text model off after some answers."""
    ids = [f"p{k}" for k in range(N)]
    dates = [datetime(2026, 5, 1, 12, tzinfo=timezone.utc) + timedelta(days=k) for k in range(N)]
    found = (ids, dates, np.zeros(N, bool), np.eye(N, 16, dtype=np.float32))
    left = SimpleNamespace(answers=0, asked=0)

    def embed(text, lang="x"):
        left.asked += 1
        if left.asked > left.answers:
            raise httpx.ConnectError("connection refused")
        v = np.zeros(16)
        v[len(text) % N] = 1
        return v

    def post(url, **k):
        vec = embed(k["files"]["text"][1])
        return httpx.Response(200, json={"clip": vec.tolist()}, request=httpx.Request("POST", url))
    monkeypatch.setattr(immich.httpx, "post", post)
    monkeypatch.setattr(immich, "ML_URLS", ["http://ml.test"])
    monkeypatch.setattr(immich, "_emb_cache", {})
    monkeypatch.setattr(immich, "candidates", lambda *a, **k: found)
    monkeypatch.setattr(immich, "assets_by_ids", lambda a: ([], [], np.zeros(0, bool), None))
    monkeypatch.setattr(immich, "album_assets", lambda a: [])
    monkeypatch.setattr(immich, "faces", lambda ids, people: {})
    monkeypatch.setattr(immich, "people", lambda *a: [])
    monkeypatch.setattr(suggest.geo, "place_words", lambda latlons: [set() for _ in latlons])
    monkeypatch.setattr(scores, "get", lambda a: {})
    return left


def project():
    return {"theme": "playa", "lyrics_lang": "es", "language": "es", "lines": [], "slots": [
        {"start": 3.0 * k, "end": 3.0 * k + 3, "lyric": t} for k, t in enumerate(["jugando en la arena", "saltando olas"])]}


@pytest.mark.parametrize("answers", [0, 1, 3])  # from the start, half way through the pool, in the middle of a shot
def test_photos_are_chosen_without_the_lyrics_and_it_is_said(library, answers):
    library.answers = answers
    said = []
    progress = lambda x: None
    progress.warn = said.append
    p = project()
    suggest.suggest(p, progress)
    assert all(s["asset"] for s in p["slots"]) and p["vectors"] is False
    assert len(said) == 1 and "without comparing them with the lyrics" in said[0]
    assert library.asked == answers + 1  # not asked again for every text


def in_spanish(text):
    token = i18n.LANG.set("es")
    try:
        return i18n.localize(text)
    finally:
        i18n.LANG.reset(token)


@pytest.mark.parametrize("status, refused", [(422, True), (500, True), (404, True), (502, False), (503, False)])
def test_a_refused_text_model_is_told_from_one_that_does_not_answer(library, monkeypatch, capsys, status, refused):
    """Immich answers a model it does not know with an error: it says which setting to check."""
    monkeypatch.setattr(immich.httpx, "post", lambda url, **k: httpx.Response(status, request=httpx.Request("POST", url)))
    said = []
    progress = lambda x: None
    progress.warn = said.append
    p = project()
    suggest.suggest(p, progress)
    assert all(s["asset"] for s in p["slots"]) and len(said) == 1
    assert ("IMMICH_CLIP_MODEL" in said[0], "did not answer" in said[0]) == (refused, not refused)
    es = in_spanish(said[0])
    assert ("rechazó" in es, "no respondió" in es) == (refused, not refused) and "sin compararlas con la letra" in es
    log = capsys.readouterr().out
    assert str(status) in log and log.count("Immich ML") == 1


def test_a_refusal_counts_even_if_another_address_is_off(library, monkeypatch):
    def post(url, **k):
        if "off" in url:
            raise httpx.ConnectError("connection refused")
        return httpx.Response(500, request=httpx.Request("POST", url))
    monkeypatch.setattr(immich.httpx, "post", post)
    for urls in (["http://ml.test", "http://off.test"], ["http://off.test", "http://ml.test"]):
        monkeypatch.setattr(immich, "ML_URLS", urls)
        with pytest.raises(immich.TextModelDown) as e:
            immich.text_embedding("playa")
        assert e.value.refused and in_spanish(str(e.value)).endswith("(revisa IMMICH_CLIP_MODEL): error 500")


def test_nothing_is_said_when_it_answers(library):
    library.answers = 99
    said = []
    progress = lambda x: None
    progress.warn = said.append
    p = project()
    suggest.suggest(p, progress)
    assert p["vectors"] is True and not said


def test_nothing_is_learned_without_the_lyrics(library):
    cue = {"lyric": "jugando en la arena", "words": [], "people": [], "month": None, "month_w": 1, "dur": 3}
    pairs = [({"ctx": {"people": []}, "cue": cue, "project": "p1", "ts": "1", "slot": 0, "action": "set"}, "p1", "p2", 1.0)]
    with pytest.raises(immich.TextModelDown):
        learn.featurize(pairs)
    library.answers = 99
    X, *_ = learn.featurize(pairs)
    assert len(X) == 1


def test_the_photo_panel_opens_without_the_text_model(library, monkeypatch):
    monkeypatch.setattr(insight, "_vocab", None)
    photo = {"id": "p1", "type": "IMAGE", "localDateTime": "2026-05-01T12:00:00Z"}
    monkeypatch.setattr(immich, "_get", lambda url, **k: [] if url == "/faces" else photo)
    monkeypatch.setattr(immich, "vectors", lambda ids: np.ones((1, 16), np.float32))
    assert insight.analyze("p1")["vector"] is None


@pytest.mark.parametrize("answers", [0, 1])
def test_the_photo_panel_opens_when_only_the_lyric_cannot_be_compared(library, monkeypatch, answers):
    """The scene tags were embedded before the text model went down: they are shown, and the lyric without its
    percentage."""
    library.answers = answers
    monkeypatch.setattr(insight, "_vocab", np.eye(len(insight.VOCAB), 16, dtype=np.float32))
    photo = {"id": "p1", "type": "IMAGE", "localDateTime": "2026-05-01T12:00:00Z"}
    monkeypatch.setattr(immich, "_get", lambda url, **k: [] if url == "/faces" else photo)
    monkeypatch.setattr(immich, "vectors", lambda ids: np.ones((1, 16), np.float32))
    monkeypatch.setattr(immich, "candidates", lambda *a, **k: (None, None, None, np.eye(60, 16, dtype=np.float32)))
    out = insight.analyze("p1", project(), 0)
    assert out["vector"] is True and out["ref_count"] == 60 and out["lyric"] == "jugando en la arena"
    assert ("lyric_pct" in out) == bool(answers)
