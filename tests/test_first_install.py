import os
"""What someone setting Slidesong up for the first time runs into: the data folder, Immich, the optional worker and
a CLIP model other than the one asked for."""
from datetime import datetime

import httpx
import numpy as np
import pytest

from slidesong import immich, insight, suggest, translate
from slidesong import api_system, store


def test_a_data_folder_that_cannot_be_written_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "access", lambda path, mode: False)
    with pytest.raises(SystemExit) as e:
        store.make_data_folder(tmp_path / "data" / "projects")
    assert "chown" in str(e.value) and "PUID" in str(e.value)
    (tmp_path / "file").write_text("in the way")
    monkeypatch.undo()
    with pytest.raises(SystemExit):
        store.make_data_folder(tmp_path / "file" / "projects")


PHOTO = "11111111-1111-4111-8111-111111111111"
WELL = {"/people": (200, {"people": []}), "/search/metadata": (200, {"assets": {"items": [{"id": PHOTO}]}}),
        "/albums": (200, []), f"/assets/{PHOTO}/thumbnail": (200, "jpeg"), "/faces": (200, [])}


def _immich(monkeypatch, **changed):
    """An Immich that answers well, except for `changed` (path -> (status, body) or an exception)."""
    answers = {**WELL, **changed.get("paths", {})}
    asked = []

    def request(method, path, **kw):
        asked.append(path)
        got = answers[path]
        if isinstance(got, Exception):
            raise got
        status, body = got
        return httpx.Response(status, text=body) if isinstance(body, str) else httpx.Response(status, json=body)
    monkeypatch.setattr(immich._client, "request", request)
    monkeypatch.setattr(immich, "_last_problem", None)
    return asked


@pytest.mark.parametrize("paths, expected", [
    ({}, None),
    ({"/people": (401, {})}, "key"),
    ({"/people": (404, {})}, "error"),
    ({"/people": (200, "<html>")}, "error"),
    ({"/people": (503, "<html>")}, "unreachable"),
    ({"/people": httpx.ConnectError("refused")}, "unreachable"),
    ({"/search/metadata": (403, {})}, "permission"),
    ({"/albums": (403, {})}, "permission"),
    ({f"/assets/{PHOTO}/thumbnail": (403, {})}, "permission"),
    ({"/faces": (403, {})}, "permission"),
    # about one photo, only a refusal counts: a thumbnail not made yet is no reason for a banner
    ({f"/assets/{PHOTO}/thumbnail": (404, {})}, None),
    ({f"/assets/{PHOTO}/thumbnail": (500, {}), "/faces": (400, {})}, None),
])
def test_why_immich_cannot_be_used(monkeypatch, paths, expected):
    _immich(monkeypatch, paths=paths)
    assert immich.problem() == expected
    assert api_system.api_immich() == {"problem": expected}


def test_an_empty_library_and_no_albums_are_fine(monkeypatch):
    asked = _immich(monkeypatch, paths={"/search/metadata": (200, {"assets": {"items": []}})})
    assert immich.problem() is None and asked == ["/people", "/search/metadata", "/albums"]


def test_the_log_says_what_showed_the_problem_once(monkeypatch, capsys):
    _immich(monkeypatch, paths={"/albums": (403, {})})
    immich.problem()
    immich.problem()
    out = capsys.readouterr().out
    assert out.count("GET /albums: HTTP 403") == 1
    monkeypatch.setattr(immich._client, "request", lambda method, path, **kw: httpx.Response(
        200, json=WELL.get(path, (200, []))[1]))
    immich.problem()
    assert "answering again" in capsys.readouterr().out


@pytest.mark.parametrize("url, token, said", [("http://gpu", "", "SLIDESONG_WORKER_URL is set"),
                                             ("", "t", "WORKER_TOKEN is set"), ("http://gpu", "t", ""), ("", "", "")])
def test_half_a_worker_setup_is_said(monkeypatch, capsys, url, token, said):
    from slidesong import remote
    monkeypatch.setattr(remote, "URL", url)
    monkeypatch.setattr(remote, "TOKEN", token)
    remote.warn_if_half_configured()
    out = capsys.readouterr().out
    assert said in out if said else out == ""


def test_vectors_of_another_clip_model_are_not_compared_with_texts(monkeypatch, capsys):
    monkeypatch.setattr(immich, "text_embedding", lambda text, lang="x": np.ones(1152, np.float32))
    monkeypatch.setattr(immich, "_mismatch_said", set())
    dates = [datetime(2026, 1, 1)] * 2
    pool = suggest.Pool(["a", "b"], dates, np.zeros(2, bool), np.ones((2, 512), np.float32), [], "beach", avoid="pool")
    assert pool.emb is None
    suggest.Pool(["a", "b"], dates, np.zeros(2, bool), np.ones((2, 512), np.float32), [], "")
    assert capsys.readouterr().out.count("IMMICH_CLIP_MODEL") == 1  # said once
    same = suggest.Pool(["a", "b"], dates, np.zeros(2, bool), np.ones((2, 1152), np.float32), [], "")
    assert same.emb is not None


def test_photos_without_vectors_join_those_with_them(monkeypatch):
    """An album's photos Smart Search has not processed, beside a library of a 512-value model."""
    class Cursor:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def cursor(self): return self
        def execute(self, *a): pass
        def fetchall(self): return []
    monkeypatch.setattr(immich, "VEC_DSN", "postgresql://x")
    monkeypatch.setattr("psycopg.connect", lambda *a, **kw: Cursor())
    assert immich.vectors(["11111111-1111-4111-8111-111111111111"]) is None
    day = [datetime(2026, 1, 1)]
    have = (["x"], day, np.zeros(1, bool), np.ones((1, 512), np.float32))
    lack = (["y"], day, np.zeros(1, bool), None)
    for a, b in ((have, lack), (lack, have)):
        emb = suggest._merge(a, b)[3]
        assert emb.shape == (2, 512) and emb.any(axis=1).sum() == 1
    assert suggest._merge(lack, (["z"], day, np.zeros(1, bool), None))[3] is None


def test_without_vectors_the_text_model_is_not_loaded_at_startup(monkeypatch):
    monkeypatch.setattr(immich, "VEC_DSN", "")
    monkeypatch.setattr(insight, "_vocab_matrix", lambda: pytest.fail("asked Immich ML for nothing"))
    insight.warm_up()


def test_the_spanish_only_translator_is_used_when_it_is_the_one_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(translate, "MODELS", {"nllb": tmp_path / "nllb", "opus": tmp_path / "opus"})
    (tmp_path / "opus").mkdir()
    (tmp_path / "opus" / "model.bin").write_bytes(b"x")
    assert translate._model_for("es") == "opus" and translate._model_for("fr") == "nllb"
    assert translate.available(lang="es") and not translate.available(lang="fr")
    assert translate._model_for(None) == "nllb"  # not told: it may not be Spanish


def test_the_worker_is_only_mentioned_when_there_is_one(monkeypatch):
    from slidesong import insights, remote
    monkeypatch.setattr(remote, "URL", "")
    monkeypatch.setattr(insights, "URL", "")
    assert api_system.api_worker()["configured"] is False and api_system.api_worker()["analysis"] is False
    monkeypatch.setattr(insights, "URL", "http://other")
    monkeypatch.setattr(insights, "TOKEN", "t")
    assert api_system.api_worker()["configured"] is False and api_system.api_worker()["analysis"] is True
