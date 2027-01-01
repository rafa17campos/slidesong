import signal
from contextlib import contextmanager

import numpy as np
import pytest

from slidesong import store

from slidesong import plan, render


def test_pick_chapters_only_biggest_local_jumps():
    jumps = [0.1, 1.5, 0.2, 1.2, 0.3, 0.1, 0.1, 0.1, 2.0]
    assert plan.pick_chapters(jumps, window=2) == {1, 8}


def test_layout_video_and_landscape(monkeypatch):
    monkeypatch.setattr(plan, "_same_scene", lambda a, b: True)
    slots = [{"asset": "a", "start": 0, "end": 3}, {"asset": "b", "start": 3, "end": 6},
             {"asset": "c", "start": 6, "end": 9}]
    metas = [{"aspect": 1.5}, {"aspect": 0.75, "video": True, "duration": 10}, {"aspect": 1.33}]
    shots = plan.layout(slots, metas)
    assert [s["kind"] for s in shots][1] == "video"
    v = shots[1]
    assert abs((v["clip_start"] + v["clip_end"]) / 2 - 5) < 0.01  # centre of the clip


def test_layout_pairs_portraits_into_diptych(monkeypatch):
    monkeypatch.setattr(plan, "_same_scene", lambda a, b: True)
    slots = [{"asset": x, "start": 3 * k, "end": 3 * k + 3} for k, x in enumerate("abc")]
    metas = [{"aspect": 1.5}, {"aspect": 0.75}, {"aspect": 0.75}]
    assert [s["kind"] for s in plan.layout(slots, metas)][-1] == "diptych"


def test_compose_transitions_shapes_and_ends():
    a = np.full((90, 160, 3), 10, np.uint8)
    b = np.full((90, 160, 3), 200, np.uint8)
    for kind in ("fade", "dipwhite", "dipblack", "zoom", "push"):
        out = render.compose(kind, 0.5, a, b, "left")
        assert out.shape == a.shape and out.dtype == np.uint8
    assert (render.compose("push", 1.0, a, b, "left") == b).all()
    assert (render.compose("fade", 0.0, a, b) == a).all()


def test_layout_respects_user_clip_start(monkeypatch):
    monkeypatch.setattr(plan, "_same_scene", lambda a, b: True)
    slots = [{"asset": "v", "start": 0, "end": 3, "clip_start": 7.0}]
    v = plan.layout(slots, [{"aspect": 1.78, "video": True, "duration": 9}])[0]
    assert v["clip_start"] == 6.0 and v["clip_end"] == 9.0  # clamped so the whole shot fits in the clip
    slots[0]["clip_start"] = 2.0
    assert plan.layout(slots, [{"aspect": 1.78, "video": True, "duration": 9}])[0]["clip_start"] == 2.0



def test_every_transition_composes_any_direction():
    import numpy as np
    from slidesong import plan, render
    a = np.zeros((90, 160, 3), np.uint8)
    b = np.full((90, 160, 3), 200, np.uint8)
    for k in plan.KINDS:
        if k in ("cut", "flash"):
            continue
        for d in ("left", "right", "up", "down"):
            for p in (0.0, np.float64(0.5), 1.0):
                f = render.compose(k, p, a, b, d)
                assert f.shape == a.shape and f.dtype == np.uint8, (k, d, p)
        assert render.compose(k, 1.0, a, b, "left").mean() > 150, k  # ends on the incoming shot


def test_subtitles_choice_and_timing():
    from slidesong import planning
    p = {"subtitles": "some", "song": {"duration": 20}, "lines": [
        {"text": "uno", "start": 1.0, "end": 2.0, "sub": True}, {"text": "dos", "start": 2.2, "end": 4.0},
        {"text": "tres", "start": 5.0, "end": 6.0, "sub": True}]}
    s = planning.subtitle_lines(p)
    assert [x["text"] for x in s] == ["uno", "tres"]
    assert s[0]["end"] <= 2.2 - 0.05 + 1e-9  # never over the next line
    assert len(planning.subtitle_lines({**p, "subtitles": "all"})) == 3
    assert planning.subtitle_lines({**p, "subtitles": "off"}) == []


def test_subtitle_overlay_wraps_long_lines():
    from slidesong import render
    rgb, alpha, y0 = render.subtitle_overlay("una frase bastante larga " * 4, 640, 360)
    short = render.subtitle_overlay("corta", 640, 360)
    assert rgb.shape[0] > short[0].shape[0] and y0 + rgb.shape[0] <= 360 and alpha.max() > 0.9


def test_a_very_long_subtitle_stays_inside_the_picture():
    from slidesong import render
    for n in (30, 120, 2500):
        rgb, alpha, y0 = render.subtitle_overlay("palabra " * n, 640, 360)
        assert y0 >= 180 and y0 + rgb.shape[0] <= 360 and alpha.max() > 0.9, n


def _rows_with_text(alpha):
    """How many separate bands of solid text there are, from top to bottom."""
    solid = (alpha[..., 0] > 0.95).any(axis=1)
    return int(solid[0]) + int((solid[1:] & ~solid[:-1]).sum())


@contextmanager
def _within(seconds):
    """Fails instead of hanging: a loop that never ends holds every preview."""
    def late(*_):
        raise AssertionError(f"not done in {seconds} s")
    old = signal.signal(signal.SIGALRM, late)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


@pytest.mark.parametrize("size", [(640, 360), (960, 540), (1920, 1080)])
@pytest.mark.parametrize("title, rows", [("Cumpleaños Extraordinariamente", 2), ("Extraordinariamente Cumpleaños", 2),
                                         ("Extraordinariamente Internacionalización Desafortunadamente", 3),
                                         ("Supercalifragilisticoespialidoso" * 2, 1)])
def test_a_title_of_long_words_has_one_in_each_row(size, title, rows):
    from slidesong import render
    with _within(5):
        _, alpha = render.title_overlay(title, *size)
    solid = alpha[..., 0] > 0.95
    assert solid.any() and not solid[:, 0].any() and not solid[:, -1].any()
    assert _rows_with_text(alpha) >= rows  # (an accent or a dot may be a band of its own)


@pytest.mark.parametrize("size", [(960, 540), (1920, 1080)])
def test_the_rows_of_a_title_have_a_similar_width(size):
    """Wrapped as it comes, this one ends in a row with one short word."""
    from slidesong import render
    W, H = size
    with _within(5):
        _, alpha = render.title_overlay("El verano que pasamos todos en casa", W, H)
    solid = alpha[..., 0] > 0.95
    last, first = solid[int(H * 0.72):int(H * 0.80)], solid[:int(H * 0.68)]
    width = lambda part: np.ptp(np.flatnonzero(part.any(axis=0)))
    assert width(last) > 0.5 * width(first)


def test_a_long_title_wraps_inside_the_picture():
    from slidesong import render
    _, short = render.title_overlay("Our summer", 960, 540)
    _, long = render.title_overlay("Our summer in the mountains with all the cousins and grandma", 960, 540)
    _, huge = render.title_overlay("palabra " * 60, 960, 540)
    assert _rows_with_text(short) == 1 and _rows_with_text(long) > 1
    for alpha in (short, long, huge):
        solid = alpha[..., 0] > 0.95
        assert not solid[:, :20].any() and not solid[:, -20:].any() and not solid[0].any()
        assert solid[int(540 * 0.7):int(540 * 0.82)].any()  # the last row is where a single one goes
    assert render.title_overlay("  ", 960, 540) is None


def test_move_overrides_and_style(monkeypatch):
    from slidesong import plan
    monkeypatch.setattr(plan, "_same_scene", lambda a, b: True)
    slots = [{"asset": f"a{k}", "start": 3.0 * k, "end": 3.0 * (k + 1)} for k in range(4)]
    land = {"aspect": 1.5, "faces": []}
    port = {"aspect": 0.75, "faces": []}
    metas = [land, port, port, land]
    sh = plan.layout(slots, metas, overrides={0: "pan_rl", 1: "single", 3: "contain_out"}, style="calm")
    kinds = [(s["slots"], s["kind"]) for s in sh]
    assert kinds[0] == ([0], "pan_rl") and ([1, 2], "diptych") not in kinds and kinds[-1] == ([3], "contain_out")
    assert all(s["amp"] == plan.MOTION["calm"] for s in sh)
    sh = plan.layout(slots, metas, overrides={1: "diptych"})
    assert ([1, 2], "diptych") in [(s["slots"], s["kind"]) for s in sh]
    calm = plan.layout(slots, [land] * 4, style="calm")
    assert all(s["kind"] in ("in", "out") for s in calm)


def test_lone_portraits_vary_and_use_partners(monkeypatch):
    from slidesong import plan
    monkeypatch.setattr(plan, "_same_scene", lambda a, b: False)  # no consecutive diptychs
    n = 12
    slots = [{"asset": f"photo-{k}", "start": 3.0 * k, "end": 3.0 * (k + 1)} for k in range(n)]
    port = {"aspect": 0.75, "faces": []}
    sh = plan.layout(slots, [port] * n, partners={k: f"partner-{k}" for k in range(n)})
    looks = [s["look"] for s in sh]
    assert len(set(looks)) >= 3                                   # varied
    assert all(a != b for a, b in zip(looks, looks[1:]))          # never the same effect twice in a row
    assert all(s.get("pair") == f"partner-{s['slots'][0]}" for s in sh if s["kind"] in ("diptych", "polaroid_pair"))
    assert not any(a.get("pair") and b.get("pair") for a, b in zip(sh, sh[1:]))  # no two pairs in a row


def test_push_after_a_vertical_pan_follows_its_direction():
    from slidesong import plan
    assert plan._push_dir({"kind": "tilt", "tilt_dir": "down"}) == "down"
    assert plan._push_dir({"kind": "tilt", "tilt_dir": "up"}) == "up"
    assert plan._push_dir({"kind": "pan_rl"}) == "right"
    # faces at the very top of a portrait photo: no room above, the camera comes up from below
    assert plan.tilt_dir(0.75, [0.3, 0.02, 0.6, 0.2]) == "down"
    assert plan.tilt_dir(0.75, [0.3, 0.5, 0.6, 0.7]) == "up"


def test_vertical_pan_never_turns_back():
    import numpy as np
    from slidesong import plan, render

    class P:  # a 9:16 portrait with the face right at the up/down limit (the case that turned back)
        id, aspect, box = "x", 0.5625, [0.31, 0.124, 0.565, 0.311]
        def image(self, px):
            return np.zeros((1600, 900, 3), np.uint8)
    c = render.Cover(P(), 480, 270, "tilt", 1600)
    ys, orig = [], c._view
    c._view = lambda z, cx, cy: (lambda r: (ys.append(r[3]), r)[1])(orig(z, cx, cy))
    for u in np.linspace(0, 1, 30):
        c.frame(u)
    d = np.diff(ys)
    assert (d <= 1e-6).all() or (d >= -1e-6).all()  # one direction only
    assert ("up" if d.sum() > 0 else "down") == plan.tilt_dir(P.aspect, P.box)


def test_zoom_moves_at_a_steady_speed():
    import numpy as np
    from slidesong import render

    class P:
        id, box = "x", None
        def image(self, px):
            return np.zeros((900, 1600, 3), np.uint8)
    free = 1e-9  # no pixelation limit: this test is about the planned move
    z = {d: render.Cover(P(), 320, 180, "in", 1600, 1.0, d, free).zmax - 1 for d in (1.0, 3.0, 4.0, 20.0)}
    assert abs(z[1.0] - 0.12) < 1e-6 and abs(z[3.0] - 0.21) < 1e-6 and abs(z[20.0] - 0.35) < 1e-6
    assert render.Cover(P(), 320, 180, "in", 1600, 0.6, 4.0, free).zmax - 1 < z[4.0]  # calm moves less


def test_whole_photo_stays_whole():
    import numpy as np
    from slidesong import render

    class P:
        id, box = "x", [0.3, 0.1, 0.6, 0.3]
        def image(self, px):
            return np.full((1800, 1012, 3), 200, np.uint8)
    for dur in (2.0, 3.2, 8.0):
        c = render.Contain(P(), 1920, 1080, 1800, True, 1.35, dur)
        f = c.frame(1.0)
        # the photo (flat 200) must not touch the top or bottom row: there is background above and below
        assert (f[0] != 200).any() and (f[-1] != 200).any(), dur
        assert c.z[1] > 1.06 or dur < 3


def test_zoom_goes_closer_with_faces_but_keeps_them():
    import numpy as np
    from slidesong import render

    class P:
        id = "x"
        def __init__(self, box):
            self.box = box
        def image(self, px):
            return np.zeros((900, 1600, 3), np.uint8)
    plain = render.Cover(P(None), 320, 180, "in", 1600, 1.0, 4.0, 1e-9).zmax
    faces = render.Cover(P([0.45, 0.4, 0.55, 0.55]), 320, 180, "in", 1600, 1.0, 4.0, 1e-9).zmax
    big = render.Cover(P([0.2, 0.1, 0.8, 0.9]), 320, 180, "in", 1600, 1.0, 4.0, 1e-9).zmax
    assert faces > plain and big < faces  # closer on small faces, held back on faces that fill the photo


def test_whole_to_face_ends_on_the_face():
    import numpy as np
    from slidesong import render

    class P:
        id, box = "x", [0.4, 0.15, 0.6, 0.3]
        def image(self, px):
            img = np.full((1600, 900, 3), 60, np.uint8)
            img[240:480, 360:540] = 250          # the "face" (box above, in pixels)
            return img
    fz = render.FaceZoom(P(), 480, 270, 1600, True, 1.0)
    start, end = fz.frame(0.0), fz.frame(1.0)
    assert (start[:, :60] != 60).any()           # starts whole: background visible at the sides
    assert end[135, 240].min() == 250            # ends with the face in the centre of the screen
    back = render.FaceZoom(P(), 480, 270, 1600, False, 1.0)
    assert np.array_equal(back.frame(1.0), start) and np.array_equal(back.frame(0.0), end)


def test_finals_are_60_fps_and_get_more_bitrate(monkeypatch):
    from slidesong import render
    monkeypatch.setenv("SLIDESONG_VCODEC", "h264_nvenc")
    a30, a60 = render.video_codec_args(1920, 30), render.video_codec_args(1920, 60)
    rate = lambda a: int(a[a.index("-maxrate") + 1].rstrip("M"))
    assert rate(a60) > rate(a30) and a60[a60.index("-cq") + 1] < a30[a30.index("-cq") + 1]
    assert render.FINAL_FPS == 60 and render.FPS == 30


def test_explicit_diptych_modes(monkeypatch):
    from slidesong import plan
    monkeypatch.setattr(plan, "_same_scene", lambda a, b: False)
    slots = [{"asset": f"a{k}", "start": 3.0 * k, "end": 3.0 * (k + 1)} for k in range(4)]
    port, land = {"aspect": 0.75, "faces": []}, {"aspect": 1.5, "faces": []}
    metas = [port, land, port, port]
    sh = plan.layout(slots, metas, partners={2: "other"}, overrides={0: "diptych_next", 2: "diptych_other"})
    got = [(s["slots"], s["kind"], s.get("pair")) for s in sh]
    assert ([0, 1], "diptych", None) in got          # with the next one, even a landscape
    assert ([2], "diptych", "other") in got          # with the chosen / found second photo


def test_one_shot_diptych_keeps_its_transition(monkeypatch):
    from slidesong import plan
    monkeypatch.setattr(plan, "_same_scene", lambda a, b: False)
    slots = [{"asset": f"a{k}", "start": 3.0 * k, "end": 3.0 * (k + 1)} for k in range(3)]
    port = {"aspect": 0.75, "faces": []}
    sh = plan.layout(slots, [port] * 3, partners={0: "other"}, overrides={0: "diptych_other"})
    assert sh[0]["slots"] == [0] and sh[0].get("pair") == "other" and sh[1]["slots"] == [1]


def test_print_captions(monkeypatch):
    from slidesong import plan
    info = {"a": {"date": "2026-07-03T10:00:00"}, "b": {"date": "2026-07-03T10:05:00"}}
    monkeypatch.setattr(plan.immich, "_info_one", lambda a: info.get(a))
    assert plan.auto_caption("a") == "julio 2026"
    proj = {"slots": [{"asset": "a"}], "captions": {}}
    caps, ids = plan.captions_for(proj, {"slots": [0], "kind": "polaroid_pair", "pair": "b"})
    assert caps == ["julio 2026", ""]                      # the same text is not repeated on the second print
    proj["captions"] = {"b": "Titisee"}
    assert plan.captions_for(proj, {"slots": [0], "kind": "polaroid_pair", "pair": "b"})[0] == ["julio 2026", "Titisee"]


def test_moves_never_pixelate_the_original():
    import numpy as np
    from slidesong import render

    class P:
        id, box = "x", [0.45, 0.2, 0.55, 0.3]           # a small face: zooming on it needs resolution
        def __init__(self, w, h):
            self.meta = {"w": w, "h": h}
            self._img = np.zeros((h // 10, w // 10, 3), np.uint8)   # loaded 10x smaller than the original
        def image(self, px):
            return self._img
    big, small = P(4000, 3000), P(1600, 1200)
    c = render.Cover(big, 1920, 1080, "in", 0, 1.0, 6.0)
    assert (1920 / c.cw) * c.zmax / render._src_k(big, big._img) <= render.MAX_MAG + 1e-6 or c.zmax == 1.0
    assert render.Cover(small, 1920, 1080, "in", 0, 1.0, 6.0).zmax == 1.0       # no room: no zoom at all
    fz = render.FaceZoom(big, 1920, 1080, 0, True, 1.0)
    assert fz.limited and fz.s1 / render._src_k(big, big._img) <= render.MAX_MAG + 1e-6
    lim, share = render.motion_limited("whole_to_face", 3072, 4080, [0.45, 0.2, 0.55, 0.3], 4.0, 1.0)
    assert lim and 0 < share < 1


def test_exchange_moves_photo_choices(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from slidesong import app as A, learn
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    monkeypatch.setattr(learn, "log", lambda *a, **k: None)
    pid = "proj1"  # (ids are 3+ chars)
    (tmp_path / pid).mkdir()
    proj = {"id": pid, "slots": [{"asset": "a", "lyric": "uno", "start": 0, "end": 3, "clip_start": 2.0},
                                 {"asset": "b", "lyric": "dos", "start": 3, "end": 6, "locked": True}],
            "shot_overrides": {"0": "tilt"}, "move": {"1": 0.5}, "transition_overrides": {"0": "fade"}}
    store.save(proj)
    resp = TestClient(A.app).post(f"/api/projects/{pid}/exchange", json={"a": 0, "b": 1})
    assert resp.status_code == 200, resp.text
    r = resp.json()
    s0, s1 = r["slots"]
    assert (s0["asset"], s1["asset"]) == ("b", "a") and s1["clip_start"] == 2.0 and "clip_start" not in s0
    assert (s0["lyric"], s1["lyric"]) == ("uno", "dos")                      # the lyric stays with the shot
    assert r["shot_overrides"] == {"1": "tilt"} and r["move"] == {"0": 0.5}  # the photo's choices travel
    assert r["transition_overrides"] == {"0": "fade"} and s0["locked"] and s1["locked"]


def test_layout_starts_a_clip_around_its_best_frame(monkeypatch):
    monkeypatch.setattr(plan, "_same_scene", lambda a, b: True)
    slots = [{"asset": "v", "start": 0, "end": 4}]
    clip = {"aspect": 1.78, "video": True, "duration": 60}
    assert plan.layout(slots, [clip])[0]["clip_start"] == 28.0  # no frame-by-frame analysis: the middle
    assert plan.layout(slots, [{**clip, "best_at": 41}])[0]["clip_start"] == 39.0
    assert plan.layout(slots, [{**clip, "best_at": 1}])[0]["clip_start"] == 0.0  # clamped to the clip
    assert plan.layout(slots, [{**clip, "best_at": 59}])[0]["clip_start"] == 56.0
    slots[0]["clip_start"] = 10.0  # the user's choice wins
    assert plan.layout(slots, [{**clip, "best_at": 41}])[0]["clip_start"] == 10.0


def test_a_video_that_cannot_be_downloaded_leaves_no_temp_file(monkeypatch, tmp_path):
    import tempfile

    import pytest
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(render.immich, "video_to_file", lambda aid, path: False)
    with pytest.raises(RuntimeError):
        render.VideoClip("v", 64, 36, 1.78, 0.0, 0.0, 0.0, 2.0)
    assert list(tmp_path.iterdir()) == []


def test_render_clips_closes_a_clip_when_it_fails(monkeypatch, tmp_path):
    import pytest
    closed = []

    class Clip:
        def __init__(self, *a):
            pass

        def frame_at(self, t):
            raise RuntimeError("cancelled")

        def close(self):
            closed.append(True)
    monkeypatch.setattr(render, "VideoClip", Clip)
    shot = {"kind": "video", "slots": [0], "start": 0.0, "end": 2.0, "clip_start": 0.0}
    project = {"slots": [{"asset": "v", "start": 0.0, "end": 2.0}], "song": {"duration": 2.0},
               "plan": {"shots": [shot], "boundaries": []}}
    with pytest.raises(RuntimeError, match="cancelled"):
        render.render_clips(project, {}, tmp_path, size=(64, 36))
    assert closed == [True]


def test_a_photo_from_its_preview_is_measured_against_the_preview(monkeypatch):
    import io

    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (1440, 960), "gray").save(buf, "JPEG")
    monkeypatch.setattr(render.immich, "fetch", lambda aid, kind: (buf.getvalue(), "image/jpeg") if kind == "preview" else None)
    ph = render.Photo("p", {"aspect": 1.5, "w": 6000, "h": 4000}, True)
    img = ph.image(1440)
    assert render._src_k(ph, img) == 1.0  # not 6000 / 1440: the original was never read


def _plain_build(monkeypatch, vectors=lambda ids: None):
    from slidesong import immich
    monkeypatch.setattr(immich, "asset_meta", lambda ids, people=None: {a: {"faces": [], "w": 1600, "h": 900} for a in ids})
    monkeypatch.setattr(immich, "vectors", vectors)
    monkeypatch.setattr(immich, "_info_one", lambda a: {})
    monkeypatch.setattr(plan, "aspect_of", lambda a, m: m.setdefault("aspect", 1.6))
    monkeypatch.setattr(plan, "_vec_cache", {})


def test_a_transition_chosen_by_hand_keeps_to_the_short_shot(monkeypatch):
    _plain_build(monkeypatch)
    slots = [{"asset": f"a{k}", "start": 1.0 * k, "end": 1.0 * k + 1} for k in range(3)]
    song = {"tempo": 60}  # 1 s beats: a whole beat would be all of the 1 s shot
    pl = plan.build({"slots": slots, "lines": [], "song": song, "transition_overrides": {"0": "fade", "1": "push"}})
    for b in pl["boundaries"]:
        assert b["override"] and b["kind"] in ("fade", "push") and 0 < b["dur"] <= 0.6
        assert b["beats"] == 0  # less than one beat, as its length says


def test_transition_lengths_fit_the_shots():
    assert plan._fit("fade", 2, 0.5, 4.0) == (2, 1.0)
    assert plan._fit("fade", 4, 0.5, 2.0) == (2, 1.0)  # 60 % of 2 s: two beats
    assert plan._fit("fade", 1, 1.0, 1.0) == (0, 0.0)  # not even a beat: the automatic cuts
    assert plan._fit("fade", 1, 1.0, 1.0, keep=True) == (0, 0.6)  # the user's pick stays, shorter than a beat
    assert plan._fit("whip", 1, 1.0, 4.0) == (1, 0.45) and plan._fit("whip", 1, 1.0, 0.5, keep=True) == (0, 0.3)
    assert plan._fit("cut", 3, 0.5, 4.0) == (0, 0.0) and plan._fit("flash", 0, 0.5, 0.2) == (0, 0.3)


def test_the_vector_cache_keeps_what_it_was_just_asked_for(monkeypatch):
    def vectors(ids):
        v = np.zeros((len(ids), 4), np.float32)
        v[:, 0] = 1
        return v
    monkeypatch.setattr(plan.immich, "vectors", vectors)
    monkeypatch.setattr(plan, "_vec_cache", {})
    monkeypatch.setattr(plan, "VEC_KEEP", 3)
    plan._vectors(["o1", "o2", "o3"])
    got = plan._vectors(["n1", "n2", "o1"])  # over the cap: the oldest go, but not these three
    assert got[:, 0].tolist() == [1, 1, 1] and set(plan._vec_cache) == {"n1", "n2", "o1"}
    assert all(v.base is None for _, v in plan._vec_cache.values())  # own copies, not views of the whole fetch
    many = [f"m{k}" for k in range(5)]
    assert plan._vectors(many)[:, 0].tolist() == [1] * 5  # more than the cap at once: none is lost


def test_plans_built_at_once_share_the_vector_cache(monkeypatch):
    import threading
    import time

    def vectors(ids):
        time.sleep(0.001)
        v = np.zeros((len(ids), 4), np.float32)
        v[:, 0] = 1
        return v
    monkeypatch.setattr(plan.immich, "vectors", vectors)
    monkeypatch.setattr(plan, "_vec_cache", {})
    monkeypatch.setattr(plan, "VEC_TTL", 0)  # always ask again: the cache is written all the time
    monkeypatch.setattr(plan, "VEC_KEEP", 50)
    errors = []

    def build(k):
        try:
            for r in range(30):
                assert plan._vectors([f"{k}-{r}-{j}" for j in range(20)])[:, 0].min() == 1
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    threads = [threading.Thread(target=build, args=(k,)) for k in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors


def test_rebuilding_a_plan_does_not_ask_for_the_vectors_again(monkeypatch):
    asked = []

    def vectors(ids):
        asked.append(list(ids))
        v = np.zeros((len(ids), 4), np.float32)
        v[:, 0] = 1
        return v
    _plain_build(monkeypatch, vectors)
    project = {"slots": [{"asset": f"a{k}", "start": 3.0 * k, "end": 3.0 * k + 3} for k in range(4)], "lines": []}
    first = plan.build(project)
    n = len(asked)
    assert n and plan.build(project) == first and len(asked) == n
