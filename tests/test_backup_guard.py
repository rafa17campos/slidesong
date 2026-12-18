"""Backups: only asked for from Slidesong's own page, one at a time, never left behind, and built without holding
up the edits of a project."""
import asyncio
import json
import threading
import zipfile
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient

from slidesong import api_system, backup, store


@pytest.fixture
def env(tmp_path, monkeypatch):
    from slidesong import app as A, scores
    data = tmp_path / "data"
    projects = data / "projects"
    projects.mkdir(parents=True)
    monkeypatch.setattr(store, "DATA", data)
    monkeypatch.setattr(store, "PROJECTS", projects)
    monkeypatch.setattr(api_system, "BACKUP_TMP", data / "cache" / "backup")
    monkeypatch.setattr(api_system, "BACKUP_LAST", data / "backup.json")
    monkeypatch.setattr(scores, "DB", data / "scores.sqlite")
    d = projects / "pr1"
    d.mkdir()
    (d / "song.mp3").write_bytes(b"ID3 song")
    (d / "history.json").write_text('{"undo": [], "redo": []}')
    (d / "project.json").write_text(json.dumps({"id": "pr1", "title": "x", "song": {"file": "song.mp3"}, "slots": []}))
    return TestClient(A.app), data


def test_a_backup_is_not_made_for_another_site(env):
    c, data = env
    for headers in ({"sec-fetch-site": "cross-site"}, {"sec-fetch-site": "same-site"},
                    {"origin": "https://evil.example"},
                    {"origin": "null"}):  # a form on a page with no referrer, over plain http
        assert c.post("/api/backup?videos=true", headers=headers).status_code == 403
    assert not (data / "cache" / "backup").exists()  # refused before anything was made
    for headers in ({}, {"sec-fetch-site": "same-origin"}, {"sec-fetch-site": "none"},
                    {"origin": "http://testserver"}):
        assert c.post("/api/backup", headers=headers).status_code == 200
    # an <img referrerpolicy="no-referrer"> elsewhere sends neither Origin nor Referer: a GET makes nothing
    assert c.get("/api/backup?videos=true").status_code == 405
    assert not list((data / "cache" / "backup").iterdir())
    assert c.get("/api/backup/info", headers={"sec-fetch-site": "cross-site"}).status_code == 200  # a cheap read


def test_costly_reads_only_from_our_page(env):
    c, _ = env
    for path in ("/api/projects/pr1/plan", "/api/projects/pr1/coverage", "/api/projects/pr1/slots/0/burst",
                 "/api/projects/pr1/slots/0/partners"):
        for headers in ({"sec-fetch-site": "cross-site"}, {"referer": "https://evil.example/page"}):
            assert c.get(path, headers=headers).status_code == 403, path
    assert c.get("/api/projects/pr1/plan", headers={"referer": "http://testserver/p/pr1"}).status_code == 200


def test_one_backup_at_a_time(env):
    c, data = env
    assert api_system.backup_lock.acquire(blocking=False)
    try:
        r = c.post("/api/backup", headers={"accept-language": "es"})
        assert r.status_code == 409 and r.json()["detail"].startswith("Se está haciendo una copia")
    finally:
        api_system.backup_lock.release()
    assert c.post("/api/backup").status_code == 200
    assert not list((data / "cache" / "backup").iterdir())  # sent and removed
    assert c.post("/api/backup").status_code == 200  # the lock was given back


def test_the_next_backup_can_start_while_one_is_downloaded(env, monkeypatch):
    """The lock is for making the zip: one being sent (slowly) holds up no one, and is still removed after."""
    c, data = env
    seen = []

    class Sent(api_system._Sent):
        async def __call__(self, scope, receive, send):
            seen.append((api_system.backup_lock.locked(), self.path.exists()))
            await super().__call__(scope, receive, send)
    monkeypatch.setattr(api_system, "_Sent", Sent)
    assert c.post("/api/backup").status_code == 200
    assert seen == [(False, True)]
    assert not list((data / "cache" / "backup").iterdir())


def test_a_backup_that_fails_leaves_nothing_and_frees_the_lock(env, monkeypatch):
    c, data = env

    def build(dest, **k):
        dest.write_bytes(b"half")
        raise OSError("disk full")
    monkeypatch.setattr(backup, "build", build)
    with pytest.raises(OSError):
        c.post("/api/backup")
    assert not list((data / "cache" / "backup").iterdir()) and not api_system.backup_lock.locked()


def test_a_download_stopped_half_way_leaves_nothing(env, tmp_path):
    zip_ = tmp_path / "b.zip"
    zip_.write_bytes(b"x" * 100)
    done = []
    r = api_system._Sent(zip_, media_type="application/zip", done=lambda: (zip_.unlink(), done.append(1)))

    async def receive():
        return {"type": "http.request"}

    async def send(msg):
        raise OSError("the browser went away")
    scope = {"type": "http", "method": "GET", "headers": [], "asgi": {"spec_version": "2.4"}}
    with pytest.raises(OSError):
        asyncio.run(r(scope, receive, send))
    assert done == [1] and not zip_.exists()


def test_files_are_added_without_holding_the_projects_lock(env, tmp_path, monkeypatch):
    c, data = env
    held = threading.local()

    @contextmanager
    def lock(pid):
        held.on = True
        try:
            yield
        finally:
            held.on = False
    real = backup._add

    def add(zf, src, name, files):
        assert not getattr(held, "on", False), name
        return real(zf, src, name, files)
    monkeypatch.setattr(backup, "_add", add)
    dest = tmp_path / "out.zip"
    backup.build(dest, data=data, projects=[("pr1", data / "projects" / "pr1")], videos=False, whole=False,
                 project_lock=lock, learn_lock=threading.Lock(), scores_lock=threading.Lock(),
                 scores_db=data / "none.sqlite")
    names = zipfile.ZipFile(dest).namelist()
    assert {"projects/pr1/project.json", "projects/pr1/history.json", "projects/pr1/song.mp3"} <= set(names)
    assert backup.verify(dest) == []


def test_the_files_are_the_ones_the_projects_json_named(env, tmp_path):
    """A song uploaded, an image removed, right after the lock is let go: the backup has what was there under it
    (the old song with its analysis); a file already gone is in neither the zip nor its manifest."""
    c, data = env
    d = data / "projects" / "pr1"
    (d / "images").mkdir()
    (d / "images" / "one.jpg").write_bytes(b"JPEG one")
    p = json.loads((d / "project.json").read_text())
    p["renders"] = [{"file": "gone.mp4"}]  # listed, but removed before the backup
    (d / "project.json").write_text(json.dumps(p))

    @contextmanager
    def lock(pid):
        yield
        new = d / "song.part"  # what the upload of a new song does
        new.write_bytes(b"ID3 a new song, much longer")
        new.replace(d / "song.mp3")
        (d / "images" / "one.jpg").unlink()
    dest = tmp_path / "out.zip"
    m = backup.build(dest, data=data, projects=[("pr1", d)], videos=True, whole=False, project_lock=lock,
                     learn_lock=threading.Lock(), scores_lock=threading.Lock(), scores_db=data / "none.sqlite")
    z = zipfile.ZipFile(dest)
    assert z.read("projects/pr1/song.mp3") == b"ID3 song"
    assert z.read("projects/pr1/images/one.jpg") == b"JPEG one"
    sizes = {f["path"]: f["size"] for f in m["files"]}
    assert sizes["projects/pr1/song.mp3"] == len(b"ID3 song")  # what was read, not the new file's size
    assert not any("gone" in n for n in [*z.namelist(), *sizes])
    assert backup.verify(dest) == []
