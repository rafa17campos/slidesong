"""The shipped analysers run in venvs of their own (torch, MediaPipe…): only the parts that need neither are taken
from them here."""
import ast
import hashlib
import importlib.util
import io
import os
import urllib.request
from pathlib import Path

import httpx
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def tag():
    spec = importlib.util.spec_from_file_location("tagger_tag", ROOT / "tagger" / "tag.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # torch and RAM++ are only imported by main()
    return mod


def _jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "red").save(buf, "JPEG")
    return buf.getvalue()


class Client:
    def __init__(self, answer):
        self.answer = answer

    def get(self, url):
        return self.answer(url)


def test_the_tagger_leaves_out_photos_it_cannot_have(tag, tmp_path):
    def answer(url):
        if "down" in url:
            raise httpx.ConnectError("down")
        if "gone" in url:
            return httpx.Response(404)
        if "bad" in url:
            return httpx.Response(200, content=b"not an image")
        return httpx.Response(200, content=_jpeg())
    client, base = Client(answer), "http://immich/api/assets/{id}/thumbnail"
    for i in ("down", "gone", "bad"):
        assert tag.fetch({"id": i}, base, client) == ({"id": i}, None)
    it, im = tag.fetch({"id": "ok"}, base, client)
    assert im.size == (8, 8) and im.mode == "RGB"
    (tmp_path / "f.jpg").write_bytes(b"broken")
    assert tag.fetch({"id": "v@1", "image": str(tmp_path / "f.jpg")}, base, client)[1] is None
    assert tag.fetch({"id": "v@6", "image": str(tmp_path / "none.jpg")}, base, client)[1] is None


@pytest.mark.parametrize("script", ["tagger/tag.py", "scorer/score.py"])
def test_analysers_take_the_key_from_the_environment(script, monkeypatch):
    src = (ROOT / script).read_text(encoding="utf-8")
    tree = ast.parse(src)
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_image_source"]
    ns = {"os": os, "httpx": httpx}
    exec(compile(tree, script, "exec"), ns)
    monkeypatch.setenv("ANALYSER_IMMICH_KEY", "key-1")
    monkeypatch.setenv("ANALYSER_TOKEN", "tok-1")
    client = ns["_image_source"]({"immich_url": "http://immich:2283", "items": []})[-1]
    assert client.headers["x-api-key"] == "key-1"
    client = ns["_image_source"]({"images_url": "http://app:8096", "items": []})[-1]
    assert client.headers["authorization"] == "Bearer tok-1"


@pytest.fixture(scope="module")
def download_checked():
    src = (ROOT / "scorer" / "score.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    tree.body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "download_checked"]
    ns = {"hashlib": hashlib, "os": os, "urllib": urllib}
    exec(compile(tree, "score.py", "exec"), ns)
    return ns["download_checked"]


def test_the_face_model_is_only_kept_when_it_is_the_one_expected(download_checked, tmp_path):
    src = tmp_path / "served.task"
    src.write_bytes(b"model bytes")
    dest = tmp_path / "face_landmarker.task"
    with pytest.raises(RuntimeError, match="not the file expected"):
        download_checked(src.as_uri(), dest, "0" * 64)
    assert list(tmp_path.iterdir()) == [src]  # neither the model nor a partial file
    download_checked(src.as_uri(), dest, hashlib.sha256(b"model bytes").hexdigest())
    assert dest.read_bytes() == b"model bytes" and sorted(tmp_path.iterdir()) == [dest, src]


def test_the_other_models_are_pinned():
    score, tag = ((ROOT / f).read_text(encoding="utf-8") for f in ("scorer/score.py", "tagger/tag.py"))
    assert "/raw/main/" not in score and "AESTHETIC_SHA256)" in score and "revision=SIGLIP_REVISION" in score
    assert "trust_remote_code" not in score and 'revision="' in tag


def test_the_face_model_is_pinned():
    src = (ROOT / "scorer" / "score.py").read_text(encoding="utf-8")
    assert "/latest/" not in src and 'LANDMARKER_SHA256 = "' in src
