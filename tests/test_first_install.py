"""What someone setting Slidesong up for the first time runs into: the data folder, Immich, the optional worker and
a CLIP model other than the one asked for."""
from datetime import datetime

import httpx
import numpy as np
import pytest

from slidesong import app as A, immich, insight, suggest, translate


def test_a_data_folder_that_cannot_be_written_says_what_to_do(tmp_path, monkeypatch):
    monkeypatch.setattr(A.os, "access", lambda path, mode: False)
    with pytest.raises(SystemExit) as e:
        A.make_data_folder(tmp_path / "data" / "projects")
    assert "chown" in str(e.value) and "PUID" in str(e.value)
    (tmp_path / "file").write_text("in the way")
    monkeypatch.undo()
    with pytest.raises(SystemExit):
        A.make_data_folder(tmp_path / "file" / "projects")


@pytest.mark.parametrize("people, search, expected", [
    ((200, {"people": []}), (200, {"assets": {}}), None),
    ((401, {}), None, "key"),
    ((200, {"people": []}), (403, {}), "permission"),
    ((404, {}), None, "error"),
    ((200, "<html>"), None, "error"),
    (httpx.ConnectError("refused"), None, "unreachable"),
    ((503, "<html>"), None, "unreachable"),
])
def test_why_immich_cannot_be_used(monkeypatch, people, search, expected):
    def request(method, path, **kw):
        got = people if path == "/people" else search
        if isinstance(got, Exception):
            raise got
        status, body = got
        return httpx.Response(status, text=body) if isinstance(body, str) else httpx.Response(status, json=body)
    monkeypatch.setattr(immich._client, "request", request)
    assert immich.problem() == expected
    assert A.api_immich() == {"problem": expected}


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
    assert A.api_worker()["configured"] is False and A.api_worker()["analysis"] is False
    monkeypatch.setattr(insights, "URL", "http://other")
    monkeypatch.setattr(insights, "TOKEN", "t")
    assert A.api_worker()["configured"] is False and A.api_worker()["analysis"] is True
