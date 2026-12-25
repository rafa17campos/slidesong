"""Files and answers made to do harm: a song that is a playlist, a tampered project.json, a worker that is not ours."""
import json
import shutil
import subprocess
import sys
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from slidesong import analyze, api_projects, backup, config, export, guard, remote, store

ffmpeg = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")


def _tone(path, *args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=duration=1", *args, str(path)], check=True)


@pytest.fixture
def playlist(tmp_path):
    """A DASH manifest called song.mp3 that points at another file of the machine."""
    _tone(tmp_path / "private.mp4", "-c:a", "aac")
    f = tmp_path / "song.mp3"
    f.write_text('<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" '
                 'mediaPresentationDuration="PT1S" profiles="urn:mpeg:dash:profile:isoff-on-demand:2011"><Period>'
                 '<AdaptationSet mimeType="audio/mp4"><Representation id="0" bandwidth="1000" codecs="mp4a.40.2">'
                 f'<BaseURL>{tmp_path}/private.mp4</BaseURL></Representation></AdaptationSet></Period></MPD>')
    return f


@ffmpeg
def test_a_playlist_is_not_a_song(playlist):
    if subprocess.run(["ffprobe", "-v", "error", str(playlist)], capture_output=True).returncode:
        pytest.skip("this ffmpeg does not read DASH")
    for read in (analyze.duration, analyze.beats):
        with pytest.raises(subprocess.CalledProcessError):
            read(playlist)
    r = subprocess.run(["ffmpeg", "-v", "error", *analyze.SONG_ONLY, "-i", str(playlist), "-f", "null", "-"],
                       capture_output=True)
    assert r.returncode != 0


@ffmpeg
@pytest.mark.parametrize("name, args", [
    ("a.mp3", []), ("a.wav", []), ("a.flac", []), ("a.m4a", ["-c:a", "aac"]),
    ("a.ogg", ["-c:a", "libvorbis"]), ("b.ogg", ["-c:a", "libopus"]), ("raw.m4a", ["-c:a", "aac", "-f", "adts"]),
])
def test_songs_are_still_read(tmp_path, name, args):
    _tone(tmp_path / name, *args)
    assert abs(analyze.duration(tmp_path / name) - 1) < 0.2


@pytest.fixture
def project(tmp_path, monkeypatch):
    projects = tmp_path / "projects"
    monkeypatch.setattr(store, "PROJECTS", projects)
    for pid in ("mine", "other"):
        (projects / pid).mkdir(parents=True)
        (projects / pid / "project.json").write_text(json.dumps(
            {"id": pid, "title": pid, "song": {"file": "song.mp3"}, "slots": [], "renders": []}))
        (projects / pid / "song.mp3").write_bytes(b"song")

    def change(**kw):
        f = projects / "mine" / "project.json"
        f.write_text(json.dumps({**json.loads(f.read_text()), **kw}))
        return projects / "mine"
    return change


def test_a_project_is_the_one_of_its_folder(project):
    project(id="other", title="tampered")
    store.save(store.load("mine"))
    assert json.loads((store.PROJECTS / "other" / "project.json").read_text())["title"] == "other"
    assert {p["id"] for p in store.all_projects()} == {"mine", "other"}


@pytest.mark.parametrize("name", ["../other/song.mp3", "/etc/passwd", "renders/../song.mp3", "project.json"])
def test_a_song_elsewhere_is_refused(project, name):
    d = project(song={"file": name})
    with pytest.raises(Exception) as e:
        store.load("mine")
    assert e.value.status_code == 409
    assert [f.name for f in backup.project_files(d, {"song": {"file": name}}, True)] in (["project.json"],
                                                                                        ["project.json"] * 2)


def test_a_backup_takes_only_the_projects_own_files(project, tmp_path):
    (tmp_path / "secret").write_text("secret")
    d = project()
    for sub in ("images", "renders"):
        (d / sub).mkdir()
        (d / sub / "good").write_bytes(b"x")
        (d / sub / "link").symlink_to(tmp_path / "secret")
    p = {"song": {"file": "song.mp3"}, "renders": [{"file": f} for f in ("good", "link", "../song.mp3", "../../../secret", None, 3)]}
    assert [str(f.relative_to(d)) for f in backup.project_files(d, p, True)] == [
        "project.json", "song.mp3", "images/good", "renders/good"]


def test_a_song_that_is_too_big_is_cut_short(project, monkeypatch):
    from slidesong import app
    project()
    monkeypatch.setattr(api_projects, "MAX_SONG", 1000)
    r = TestClient(app.app).post("/api/projects/mine/song", files={"file": ("a.mp3", b"x" * 2000)}, headers={"host": "localhost"})
    assert r.status_code == 413 and "512 MB" in r.json()["detail"]
    assert sorted(f.name for f in (store.PROJECTS / "mine").iterdir()) == ["project.json", "song.mp3"]


@pytest.mark.parametrize("clips", [None, {}, ["x"], [{}], [{"file": 1}], [{"file": "../../project.json"}],
                                   [{"file": "/etc/passwd"}], [{"file": "shot_001.mp4\n"}],
                                   [{"file": "shot_001.mp4"}, {"file": "shot_001.mp4/../x"}]])
def test_the_workers_clips_are_only_clips(clips):
    with pytest.raises(ValueError):
        export.checked_clips(clips)
    good = [{"file": "shot_001.mp4"}, {"file": "shot_1000.mp4"}]
    assert export.checked_clips(good) == good


def _body_app(limits):
    from fastapi import Body, FastAPI
    a = FastAPI()

    @a.post("/x")
    def x(b: dict = Body(...)):
        return len(b)
    a.add_middleware(guard.BodyLimit, **limits)
    return TestClient(a)


def test_bodies_have_a_limit_whatever_they_say_they_measure():
    c = _body_app({"files": 5000, "other": 100})
    big = json.dumps({"a": "x" * 200}).encode()
    json_type = {"content-type": "application/json"}
    assert c.post("/x", json={"a": 1}).status_code == 200
    assert c.post("/x", content=big, headers=json_type).status_code == 413
    assert c.post("/x", content=iter([big[:50], big[50:]]), headers=json_type).status_code == 413  # no Content-Length


@pytest.mark.parametrize("value, used", [("change-me", ""), ("change-me-same-as-the-app", ""), (" s3cret ", "s3cret"), ("", "")])
def test_the_example_token_is_no_token(monkeypatch, value, used):
    monkeypatch.setenv("X_TOKEN", value)
    assert config.token("X_TOKEN") == used


def test_the_page_is_not_framed_elsewhere(tmp_path, monkeypatch):
    from slidesong import app, web
    (tmp_path / "index.html").write_text("<!doctype html>")
    monkeypatch.setattr(web, "WEB", tmp_path)
    r = TestClient(app.app).get("/", headers={"host": "localhost"})
    assert r.status_code == 200 and r.headers["content-security-policy"] == "frame-ancestors 'self'"


# ---------------- the worker, over real HTTP ----------------

@pytest.fixture(scope="module")
def real_worker(tmp_path_factory):
    import os
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("IMMICH", "WORKER", "SLIDESONG"))}
    env.update(WORKER_TOKEN="right", WORKER_TOKENS="lib:lib-tok, bad:change-me", WORKER_DIR=str(tmp_path_factory.mktemp("w")),
               SLIDESONG_DATA=str(tmp_path_factory.mktemp("d")))
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "slidesong.worker:app", "--port", str(port), "--log-level", "error"], env=env)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            try:
                httpx.get(url + "/health", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        yield url
    finally:
        p.terminate()
        p.wait()


@pytest.mark.parametrize("token, ok", [("right", True), ("lib-tok", True), ("wrong", False), ("change-me", False)])
def test_only_a_worker_with_the_token_is_used(real_worker, monkeypatch, token, ok):
    monkeypatch.setattr(remote, "URL", real_worker)
    monkeypatch.setattr(remote, "TOKEN", token)
    h = remote.health()
    assert bool(h) is ok
    assert not h or (h["ok"] and "proofs" not in h)


def test_the_token_is_not_sent_to_whoever_has_the_workers_address(monkeypatch, capsys):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    seen = []

    class Impostor(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, self.headers.get("authorization")))
            body = json.dumps({"ok": True, "busy": False, "scorer": True, "proofs": ["é", None, "0" * 64]}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    server = HTTPServer(("127.0.0.1", 0), Impostor)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(remote, "URL", f"http://127.0.0.1:{server.server_port}")
        monkeypatch.setattr(remote, "TOKEN", "right")
        monkeypatch.setattr(remote, "_unproven", False)
        assert remote.health() is None and remote.available() is None and remote.wait_free() is None
    finally:
        server.shutdown()
        server.server_close()
    assert len(seen) == 3 and all(auth is None for _, auth in seen)
    assert capsys.readouterr().out.count("does not prove") == 1


def test_without_a_token_the_worker_reads_nothing(real_worker):
    import socket
    from urllib.parse import urlsplit
    # says a big body is coming, and never sends it: the answer does not wait for it
    with socket.create_connection(("127.0.0.1", urlsplit(real_worker).port), timeout=5) as s:
        s.sendall(b"POST /render HTTP/1.1\r\nHost: x\r\nContent-Type: multipart/form-data; boundary=b\r\nContent-Length: 1000000\r\n\r\n")
        assert s.recv(100).startswith(b"HTTP/1.1 401")
    auth = {"authorization": "Bearer right"}
    assert httpx.post(real_worker + "/render", headers=auth).status_code == 422  # let in: only the fields are missing
    assert httpx.get(real_worker + "/jobs/nope", headers=auth).status_code == 404
