import random
from pathlib import Path

import numpy as np
import opentimelineio as otio

from slidesong import export, render


def _project():
    slots = [{"lyric": f"línea {k}", "asset": f"a{k}", "start": 3.0 * k, "end": 3.0 * (k + 1)} for k in range(3)]
    plan = {"boundaries": [{"after_slot": 0, "kind": "fade", "dur": 0.8, "reason": "verse"},
                           {"after_slot": 1, "kind": "whip", "dur": 0.4, "reason": "estribillo"}]}
    return {"slots": slots, "plan": plan, "song": {"duration": 9.0}}


def _clips():
    return [{"file": f"shot_{k + 1:03d}.mp4", "start": 3.0 * k, "end": 3.0 * (k + 1), "head": 0.0 if k == 0 else 0.5,
             "tail": 0.0 if k == 2 else 0.5, "frames": int((3.0 + (0 if k == 0 else 0.5) + (0 if k == 2 else 0.5)) * 30),
             "kind": "in", "slots": [k]} for k in range(3)]


def test_timeline_places_clips_and_dissolves_only_fades():
    tl = export.timeline(_project(), _clips(), "song.mp3", 9.0, "Prueba")
    v, a = tl.tracks
    clips = [c for c in v if isinstance(c, otio.schema.Clip)]
    trans = [t for t in v if isinstance(t, otio.schema.Transition)]
    assert len(clips) == 3 and len(trans) == 1  # the fade, not the whip
    assert v.range_of_child_at_index(0).start_time.to_seconds() == 0
    assert abs(v.duration().to_seconds() - 9.0) < 1 / 30
    assert clips[1].source_range.start_time.to_seconds() == 0.5  # the handle is skipped
    assert abs(a.duration().to_seconds() - 9.0) < 1 / 30
    for adapter in ("otio_json", "fcp_xml"):
        assert otio.adapters.write_to_string(tl, adapter)


def test_timeline_does_not_drift_over_many_shots():
    n, d = 60, 2.0172  # 60.5 frames each: rounded one by one, the track would end 30 frames off
    slots = [{"lyric": "", "asset": f"a{k}", "start": d * k, "end": d * (k + 1)} for k in range(n)]
    clips = [{"file": f"shot_{k + 1:03d}.mp4", "start": d * k, "end": d * (k + 1), "head": 0.5, "tail": 0.5,
              "frames": int(round((d + 1) * 30)), "kind": "in", "slots": [k]} for k in range(n)]
    clips[0]["start"] = slots[0]["start"] = 0.3  # a gap before the first shot
    song = d * n
    tl = export.timeline({"slots": slots, "plan": {"boundaries": []}}, clips, "song.mp3", song, "Prueba")
    v, a = tl.tracks
    assert v.duration().value == round(song * 30) == a.duration().value
    starts = [v.range_of_child(c).start_time.value for c in v if isinstance(c, otio.schema.Clip)]
    assert starts == [round(c["start"] * 30) for c in clips]


def test_transitions_table_lists_every_cut():
    t = export.transitions_table(_project(), _clips())
    assert "Fade" in t and "Whip pan" in t


def test_rendered_clips_hold_every_frame_the_timeline_cuts(monkeypatch, tmp_path):
    """render_clips writes whole frames of the song and the timeline cuts exactly those: no source range past the
    clip, no dissolve longer than the handles left (rounding each length on its own missed a frame in ~1 clip in 8)."""
    written = {}

    class Proc:
        def __init__(self, cmd, stdin=None):
            self.name, self.n, self.stdin = Path(cmd[-1]).name, 0, self

        def write(self, b):
            self.n += 1

        def close(self):
            written[self.name] = self.n

        def wait(self):
            return 0

        def poll(self):
            return 0

    class Clip:
        def __init__(self, *a):
            pass

        def frame_at(self, t):
            return np.zeros((2, 2, 3), np.uint8)

        def close(self):
            pass
    monkeypatch.setattr(render.subprocess, "Popen", Proc)
    monkeypatch.setattr(render, "VideoClip", Clip)
    rnd = random.Random(7)
    for _ in range(20):
        cuts = [rnd.choice([0.0, rnd.uniform(0, 1)])]
        for _ in range(30):
            cuts.append(cuts[-1] + rnd.uniform(0.2, 4.0))
        song = cuts[-1] + rnd.choice([0.0, rnd.uniform(0, 1)])
        n = len(cuts) - 1
        slots = [{"asset": f"v{k}", "start": cuts[k], "end": cuts[k + 1], "lyric": ""} for k in range(n)]
        shots = [{"kind": "video", "slots": [k], "start": cuts[k], "end": cuts[k + 1], "clip_start": 0.0}
                 for k in range(n)]
        bounds = [{"after_slot": k, "kind": "fade", "dur": rnd.uniform(0.05, 1.5)} for k in range(n - 1)]
        project = {"slots": slots, "song": {"duration": song}, "plan": {"shots": shots, "boundaries": bounds}}
        clips = render.render_clips(project, {}, tmp_path, size=(2, 2))
        assert all(written[c["file"]] == c["frames"] for c in clips)
        items = list(export.timeline(project, clips, "song.mp3", song, "Prueba").tracks[0])
        cut = [it for it in items if isinstance(it, otio.schema.Clip)]
        for it, c in zip(cut, clips):
            sr, av = it.source_range, it.media_reference.available_range
            assert 0 <= sr.start_time.value and sr.end_time_exclusive().value <= av.duration.value
            assert sr.duration.value == export._f(c["end"]) - export._f(c["start"])  # nothing had to be clamped
        for k, it in enumerate(items):
            if isinstance(it, otio.schema.Transition):
                before, after = items[k - 1], items[k + 1]
                tail = before.media_reference.available_range.duration.value - before.source_range.end_time_exclusive().value
                assert 1 <= it.out_offset.value <= tail and it.in_offset.value <= after.source_range.start_time.value
                assert it.out_offset.value == min(export._f(bounds[cut.index(before)]["dur"] / 2), tail,
                                                  after.source_range.start_time.value)


def test_srt_format():
    t = export.srt([{"start": 1.5, "end": 3.25, "text": "Hola"}, {"start": 61, "end": 62.5, "text": "Adiós"}])
    assert "1\n00:00:01,500 --> 00:00:03,250\nHola" in t and "00:01:01,000 --> 00:01:02,500" in t
