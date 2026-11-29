"""Videos made with the project's own images: no Immich, a few images over the parts of the song."""
import io
import json
import shutil
import zipfile

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from PIL import Image

from slidesong import analyze, app as A, backup, own, remote, render

LYRICS = "[Verse]\nfirst line\nsecond line\n[Chorus]\nsing along\nsing again"


def png(color, size=(1600, 900)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(A.config, "DATA", tmp_path)
    monkeypatch.setattr(A, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(remote, "URL", "")
    A.PROJECTS.mkdir()
    c = TestClient(A.app)
    pid = c.post("/api/projects", data={"title": "Own"}).json()["id"]
    lines = [{"text": t, "start": s, "end": s + 3, "section": sec} for (t, s), sec in zip(
        [("first line", 1), ("second line", 6), ("sing along", 20), ("sing again", 26)],
        analyze.lyric_sections(LYRICS))]
    beats = [k * 0.5 for k in range(80)]

    def analyzed(p):
        p.update(lyrics=LYRICS, lines=lines, song={"file": "song.wav", "duration": 40.0, "beats": beats,
                                                  "tempo": 120, "features": {}})
        p["slots"] = analyze.plan_slots(40.0, beats, lines, "normal")
    A.update(pid, analyzed)
    sf.write(A.PROJECTS / pid / "song.wav", 0.2 * np.sin(np.arange(40 * 8000) * 0.3), 8000)
    assert c.patch(f"/api/projects/{pid}", json={"source": "own"}).status_code == 200
    return c, pid


def upload(c, pid, *colors):
    r = c.post(f"/api/projects/{pid}/images",
               files=[("files", (f"{x}.png", png(x), "image/png")) for x in colors])
    assert r.status_code == 200, r.text
    return r.json()


def test_one_shot_per_part_and_subtitles_on(project):
    c, pid = project
    p = c.get(f"/api/projects/{pid}").json()
    assert p["pace"] == "parts" and p["subtitles"] == "all"
    assert [(s["start"], s["end"]) for s in p["slots"]] == [(0.0, 20.0), (20.0, 40.0)]


def test_images_take_turns_and_pins_stay(project):
    c, pid = project
    p = upload(c, pid, "red", "blue")
    red, blue = p["images"]
    assert own.is_own(red) and [s["asset"] for s in p["slots"]] == [red, blue]
    p = c.post(f"/api/projects/{pid}/slots/1", json={"action": "set", "asset": red}).json()
    assert p["slots"][1]["asset"] == red and p["slots"][1]["locked"]
    p = upload(c, pid, "green")  # the pinned shot keeps its image; the other avoids it
    assert p["slots"][1]["asset"] == red and p["slots"][0]["asset"] != red
    p = c.delete(f"/api/projects/{pid}/images/{red}").json()
    assert red not in p["images"] and red not in [s["asset"] for s in p["slots"]]
    p = c.post(f"/api/projects/{pid}/undo").json()
    assert red in p["images"] and p["slots"][1]["asset"] == red
    assert c.get(f"/api/assets/{red}/thumbnail").headers["content-type"] == "image/jpeg"


def test_only_its_own_images_and_only_real_ones(project):
    c, pid = project
    r = c.post(f"/api/projects/{pid}/slots/0", json={"action": "set", "asset": own.new_id()})
    assert r.status_code == 404
    r = c.post(f"/api/projects/{pid}/images", files=[("files", ("x.jpg", b"<html>", "image/jpeg"))])
    assert r.status_code == 400
    assert own.path("00000000-../../secrets") is None


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://127.0.0.1:8096/api/projects", "http://[::1]/x.jpg",
                                 "http://192.168.1.10/x.jpg", "http://localhost/x.jpg", "http://100.64.0.1/x.jpg"])
def test_links_into_the_home_network_are_refused(project, url):
    c, pid = project
    assert c.post(f"/api/projects/{pid}/images/link", json={"url": url}).status_code == 400


def test_switching_back_to_immich_drops_them_and_can_be_undone(project):
    c, pid = project
    upload(c, pid, "red")
    p = c.patch(f"/api/projects/{pid}", json={"source": "immich"}).json()
    assert p["pace"] == "normal" and not any(s.get("asset") for s in p["slots"])
    p = c.post(f"/api/projects/{pid}/undo").json()
    assert p["source"] == "own" and all(s.get("asset") for s in p["slots"])


def test_copied_and_backed_up_with_the_project(project, tmp_path):
    c, pid = project
    aid = upload(c, pid, "red")["images"][0]
    new = c.post(f"/api/projects/{pid}/duplicate", json={"title": "Copy"}).json()["id"]
    assert (A.PROJECTS / new / "images" / f"{aid}.jpg").exists()
    names = zipfile.ZipFile(io.BytesIO(c.get(f"/api/backup?project={pid}").content)).namelist()
    assert f"projects/{pid}/images/{aid}.jpg" in names


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_makes_the_video_without_immich(project, tmp_path):
    c, pid = project
    upload(c, pid, "red", "blue")
    song = A.PROJECTS / pid / "song.wav"
    p = A.ensure_plan(pid)
    assert len(p["plan"]["shots"]) == 2 and not p["plan"]["repeats"]
    out = tmp_path / "out.mp4"
    render.render({**p, "subs": A.subtitle_lines(p)}, p["assets"], song, out, (320, 180), None,
                  use_original=True, fps=10)
    assert out.stat().st_size > 1000
