"""Strict order with a pin left out of it: the shots around that pin take their bounds from their neighbours in the
order, so near-duplicate swaps and added clips never break it nor reuse another shot's photo."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from slidesong import immich, scores, suggest

N = 40  # pool: photo k taken on day k


class FakePool:
    """Scores from a table: SCORE[shot][photo]; every other photo scores 0."""

    def __init__(self, ids, dates, favs, emb, *a, **k):
        self.emb, self.base = emb, np.zeros(len(ids))
        self.is_video = np.array([int(a[1:]) in VIDEOS for a in ids])
        self.shirtless_mode = "show"

    def apply_scores(self, qs):
        pass

    def load_faces(self, subset):
        pass

    def row(self, cue, subset):
        r = np.zeros(len(subset))
        for j, v in SCORE[cue["i"]].items():
            r[list(subset).index(j)] = v
        return r, np.zeros(len(subset))

    def why(self, *a):
        return {}


SCORE, VIDEOS = {}, set()


@pytest.fixture
def run(monkeypatch):
    ids = [f"p{k}" for k in range(N)]
    t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    dates = [t0 + timedelta(days=k) for k in range(N)]
    monkeypatch.setattr(suggest, "Pool", FakePool)
    monkeypatch.setattr(suggest, "slot_cues", lambda slots, *a, **k: [{"i": i, "people": []} for i in range(len(slots))])
    monkeypatch.setattr(suggest, "_all_names", lambda: [])
    monkeypatch.setattr(suggest, "project_weights", lambda p: {})
    monkeypatch.setattr(suggest, "_lively_slots", lambda p: set())
    monkeypatch.setattr(immich, "album_assets", lambda a: [])
    monkeypatch.setattr(immich, "assets_by_ids", lambda a: ([], [], np.zeros(0, bool), None))
    monkeypatch.setattr(scores, "get", lambda a: {})

    def go(score, pins, alike=(), videos=(), mode="off"):
        SCORE.clear()
        SCORE.update(score)
        VIDEOS.clear()
        VIDEOS.update(videos)
        emb = np.eye(N, dtype=np.float32)
        for a, b in alike:  # b looks just like a
            emb[b] = emb[a]
        monkeypatch.setattr(immich, "candidates", lambda *a, **k: (list(ids), list(dates), np.zeros(N, bool), emb))
        slots = [{"start": i, "end": i + 1, "lyric": ""} for i in range(len(score))]
        for i, k in pins.items():
            slots[i].update(asset=f"p{k}", locked=True)
        p = {"slots": slots, "order": "strict", "videos": mode, "lyrics_lang": "es"}
        suggest._suggest(p)
        return [int(s["asset"][1:]) for s in p["slots"]]
    return go


def test_a_near_duplicate_swaps_between_the_ordered_neighbours(run):
    # shot 2 pinned to photo 1: out of order (no room before it), it bounds nothing. Shot 3's photo 20 looks just
    # like shot 1's 10; its next best, 5, comes before shot 1's photo, and 28 after shot 4's (yet among the
    # alternatives shown around 20)
    path = run({0: {3: 100}, 1: {10: 100}, 2: {}, 3: {20: 100, 5: 90, 28: 85, 15: 80}, 4: {25: 100}}, {2: 1},
               alike=[(10, 20)])
    assert path == [3, 10, 1, 15, 25]


def test_a_near_duplicate_never_takes_a_later_pins_photo(run):
    # shot 4 pinned to photo 1, out of order; shot 1's photo 5 looks just like shot 0's 0: photo 1 is the best
    # left between shots 0 and 2, but it is the pin's
    path = run({0: {0: 100}, 1: {5: 100, 1: 95, 7: 90}, 2: {10: 100}, 3: {20: 100}, 4: {}, 5: {30: 100}}, {4: 1},
               alike=[(0, 5)])
    assert path == [0, 7, 10, 20, 1, 30] and len(set(path)) == 6


def test_a_clip_goes_between_the_ordered_neighbours(run):
    # clip 5 fits shot 3 better than clip 15, but it comes before shot 1's photo
    path = run({0: {3: 100}, 1: {10: 100}, 2: {}, 3: {20: 100, 5: 99, 15: 98}, 4: {30: 100}}, {2: 1},
               videos={5, 15}, mode="many")
    assert path == [3, 10, 1, 15, 30]
