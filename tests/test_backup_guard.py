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
                    {"referer": "https://evil.example/page"}):
        assert c.get("/api/backup?videos=true", headers=headers).status_code == 403
    assert not (data / "cache" / "backup").exists()  # refused before anything was made
    for headers in ({}, {"sec-fetch-site": "same-origin"}, {"sec-fetch-site": "none"},
                    {"referer": "http://testserver/"}):
        assert c.get("/api/backup", headers=headers).status_code == 200
    assert c.get("/api/backup/info", headers={"sec-fetch-site": "cross-site"}).status_code == 200  # a cheap read
    assert c.get("/api/projects/pr1/plan", headers={"sec-fetch-site": "cross-site"}).status_code == 403  # it writes


def test_one_backup_at_a_time(env):
    c, data = env
    assert api_system.backup_lock.acquire(blocking=False)
    try:
        r = c.get("/api/backup", headers={"accept-language": "es"})
        assert r.status_code == 409 and r.json()["detail"].startswith("Se está haciendo una copia")
    finally:
        api_system.backup_lock.release()
    assert c.get("/api/backup").status_code == 200
    assert not list((data / "cache" / "backup").iterdir())  # sent and removed
    assert c.get("/api/backup").status_code == 200  # the lock was given back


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
