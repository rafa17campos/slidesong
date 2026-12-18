"""Videos made with the project's own images: no Immich, a few images over the parts of the song."""
import io
import json
import shutil
import time
import zipfile

import httpx
import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient
from PIL import Image

from slidesong import analyze, app as A, own, remote, render
from slidesong import config, jobs, planning, store

LYRICS = "[Verse]\nfirst line\nsecond line\n[Chorus]\nsing along\nsing again"


def png(color, size=(1600, 900)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(store, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(remote, "URL", "")
    store.PROJECTS.mkdir()
    c = TestClient(A.app)
    pid = c.post("/api/projects", data={"title": "Own", "source": "own"}).json()["id"]
    lines = [{"text": t, "start": s, "end": s + 3, "section": sec} for (t, s), sec in zip(
        [("first line", 1), ("second line", 6), ("sing along", 20), ("sing again", 26)],
        analyze.lyric_sections(LYRICS))]
    beats = [k * 0.5 for k in range(80)]

    def analyzed(p):
        p.update(lyrics=LYRICS, lines=lines, song={"file": "song.wav", "duration": 40.0, "beats": beats,
                                                  "tempo": 120, "features": {}})
        p["slots"] = analyze.plan_slots(40.0, beats, lines, p["pace"])
    store.update(pid, analyzed)
    sf.write(store.PROJECTS / pid / "song.wav", 0.2 * np.sin(np.arange(40 * 8000) * 0.3), 8000)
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


def test_the_kind_is_kept_for_good(project):
    c, pid = project
    upload(c, pid, "red")
    c.patch(f"/api/projects/{pid}", json={"source": "immich", "motion": "calm"})
    p = store.load(pid)
    assert p["source"] == "own" and p["motion"] == "calm" and all(s.get("asset") for s in p["slots"])
    immich = c.post("/api/projects", data={"title": "Photos"}).json()["id"]
    assert store.load(immich)["source"] == "immich"
    assert c.post(f"/api/projects/{immich}/images", files=[("files", ("a.png", png("red"), "image/png"))]).status_code == 409
    assert c.post("/api/projects", data={"title": "x", "source": "other"}).status_code == 400


def test_an_older_undo_step_brings_back_the_kind_too(project):
    from slidesong import history
    c, pid = project
    upload(c, pid, "red")
    p = store.load(pid)
    before = {**history.snapshot(p), "source": history._MISSING}  # an Immich project, before a switch
    for s in before["slots"]:
        s.pop("asset", None)
    history.push(store.PROJECTS / pid, "change where the images come from", before)
    p = c.post(f"/api/projects/{pid}/undo").json()
    assert p["source"] == "immich" and not any(s.get("asset") for s in p["slots"])  # back to Immich
    old = {k: v for k, v in history.snapshot(store.load(pid)).items() if k not in history.OPTIONAL}
    history.push(store.PROJECTS / pid, "change the theme", old)  # a step recorded before: no kind in it
    p = c.post(f"/api/projects/{pid}/undo").json()
    assert p["source"] == "immich"


def test_copied_and_backed_up_with_the_project(project, tmp_path):
    c, pid = project
    aid = upload(c, pid, "red")["images"][0]
    new = c.post(f"/api/projects/{pid}/duplicate", json={"title": "Copy"}).json()["id"]
    assert (store.PROJECTS / new / "images" / f"{aid}.jpg").exists()
    names = zipfile.ZipFile(io.BytesIO(c.post(f"/api/backup?project={pid}").content)).namelist()
    assert f"projects/{pid}/images/{aid}.jpg" in names


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_makes_the_video_without_immich(project, tmp_path):
    c, pid = project
    upload(c, pid, "red", "blue")
    song = store.PROJECTS / pid / "song.wav"
    p = planning.ensure_plan(pid)
    assert len(p["plan"]["shots"]) == 2 and not p["plan"]["repeats"]
    out = tmp_path / "out.mp4"
    render.render({**p, "subs": planning.subtitle_lines(p)}, p["assets"], song, out, (320, 180), None,
                  use_original=True, fps=10)
    assert out.stat().st_size > 1000


def test_spreading_again_changes_the_turns(project):
    c, pid = project
    red, blue = upload(c, pid, "red", "blue")["images"]
    p = store.load(pid)
    own.spread(p, again=True)
    assert [s["asset"] for s in p["slots"]] == [blue, red]


def test_a_failed_batch_leaves_no_files(project, monkeypatch):
    c, pid = project
    files = [("files", ("a.png", png("red"), "image/png")), ("files", ("b.png", b"broken", "image/png"))]
    assert c.post(f"/api/projects/{pid}/images", files=files).status_code == 400
    monkeypatch.setattr(own, "MAX_PIXELS", 1000)
    assert c.post(f"/api/projects/{pid}/images", files=files[:1]).status_code == 400
    assert not list((store.PROJECTS / pid).glob("images/*"))


def test_names_fit_any_file_system():
    assert own.safe_name('photo?1:"x".png') == "photo_1__x_.jpg"
    assert own.safe_name("a\\b.png") == "a_b.jpg" and own.safe_name("..") == "image.jpg"


def test_a_link_tries_the_next_address(monkeypatch):
    asked = []

    def send(client, req, **kw):
        asked.append(req.url.host)
        if len(asked) == 1:
            raise httpx.ConnectError("no route")
        return httpx.Response(200, content=b"bytes", headers={"content-type": "image/png"}, request=req)
    monkeypatch.setattr(own, "_public_addresses", lambda host, port: ["2001:4860::1", "8.8.8.8"])
    monkeypatch.setattr(httpx.Client, "send", send)
    assert own.download("https://example.com/x.png") == (b"bytes", "x.png")
    assert asked == ["2001:4860::1", "8.8.8.8"]


def test_extra_folders_are_forgotten(tmp_path):
    with own.root(tmp_path):
        assert tmp_path in own._extra_roots
    assert tmp_path not in own._extra_roots


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
def test_the_worker_renders_with_the_images_sent(project, tmp_path, monkeypatch):
    from slidesong import worker
    c, pid = project
    upload(c, pid, "red", "blue")
    p = planning.ensure_plan(pid)
    files = jobs.own_files(p["images"])
    monkeypatch.setattr(worker, "TOKENS", {"slidesong": "t"})
    monkeypatch.setattr(worker.config, "DATA", tmp_path / "elsewhere")  # the project's folder is not there
    monkeypatch.setitem(render.SIZES, "preview", (160, 90))
    monkeypatch.setattr(render, "FPS", 5)
    w = TestClient(worker.app)
    auth = {"Authorization": "Bearer t"}
    sent = [("song", ("song.wav", (store.PROJECTS / pid / "song.wav").read_bytes()))] + remote._images(files)
    jid = w.post("/render", headers=auth, data={"project": json.dumps(p, default=str)}, files=sent).json()["id"]
    for _ in range(600):
        job = w.get(f"/jobs/{jid}", headers=auth).json()
        if job["state"] not in ("running", "queued"):
            break
        time.sleep(0.1)
    assert job["state"] == "done", job
    assert not own._extra_roots
