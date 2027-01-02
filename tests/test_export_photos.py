"""The original photos of an editable project: all in the zip, none held in memory, and the missing ones said."""
import json
import zipfile

import pytest

from slidesong import immich, jobs, planning, remote, render, store


class Held(tuple):
    """A (name, bytes) pair; `now` counts those not let go yet."""
    now = most = 0

    def __init__(self, pair):
        Held.now += 1
        Held.most = max(Held.most, Held.now)

    def __del__(self):
        Held.now -= 1


@pytest.fixture
def export(tmp_path, monkeypatch):
    """export(photos that do not download) -> (names in the zip, what the user is told, most photos held at once)."""
    ids = ["a", "b", "c", "d"]
    d = tmp_path / "proj1"
    d.mkdir()
    (d / "song.mp3").write_bytes(b"song")
    (d / "project.json").write_text(json.dumps({
        "id": "proj1", "title": "t", "song": {"file": "song.mp3", "duration": 12}, "lines": [],
        "slots": [{"asset": a, "start": 3 * k, "end": 3 * k + 3} for k, a in enumerate(ids)],
        "assets": {a: {"faces": []} for a in ids}}))
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    monkeypatch.setattr(planning, "ensure_plan", lambda pid: {**store.load(pid), "plan": {"shots": [], "boundaries": []}})
    monkeypatch.setattr(remote, "wait_free", lambda *a, **k: None)
    monkeypatch.setattr(render, "render_clips", lambda *a, **k: [])
    monkeypatch.setattr(immich, "_info_one", lambda a: {"name": f"{a}.jpg"})

    def go(missing=()):
        real, said = jobs._export_photo, []
        monkeypatch.setattr(immich, "fetch", lambda a, kind: None if a in missing else (a.encode() * 10, "image/jpeg"))
        monkeypatch.setattr(jobs, "_export_photo", lambda *a: (got := real(*a)) and Held(got))
        monkeypatch.setattr(Held, "most", 0)
        progress = lambda x: None
        progress.where, progress.warn = (lambda *a, **k: None), said.append
        jobs.job_export("proj1")(progress)
        with zipfile.ZipFile(d / "exports" / store.load("proj1")["exports"][0]["file"]) as z:
            photos = {n: z.read(n) for n in z.namelist() if n.startswith("photos/")}
        assert [f.suffix for f in (d / "exports").iterdir()] == [".zip"]  # nothing else left behind
        return photos, said, Held.most
    return go


def test_every_photo_is_in_the_zip_without_holding_them_all(export):
    photos, said, most = export()
    assert photos == {f"photos/shot_{n:03d}_{a}.jpg": a.encode() * 10 for n, a in enumerate("abcd", 1)}
    assert not said and most <= 2


def test_the_photos_that_could_not_be_downloaded_are_said(export):
    photos, said, _ = export(missing=("b", "d"))
    assert sorted(photos) == ["photos/shot_001_a.jpg", "photos/shot_003_c.jpg"]
    assert said == ["Photos left out of the export because they could not be downloaded: 2"]
