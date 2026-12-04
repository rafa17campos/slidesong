"""The "videos" setting is a share to aim at, not only a cap: clips replace the photos whose fit they lose least."""
import numpy as np

from slidesong import suggest

# pool: 0-5 photos, 6-9 clips; 6 shots, shot i shows photo i
IS_VIDEO = np.array([False] * 6 + [True] * 4)
DAY = np.arange(10)


def scores(loss):
    """Each photo fits its own shot with 5; the clips fit every shot with 5 - loss[shot]."""
    s = np.zeros((6, 10))
    for i in range(6):
        s[i, i] = 5.0
        s[i, 6:] = 5.0 - loss[i]
    return s


def fill(loss, target, locked=(), lively=(), window=None, day=DAY):
    path = list(range(6))
    return suggest._fill_videos(path, scores(loss), IS_VIDEO, set(locked), day, set(lively), target, window)


def clips(path):
    return [i for i, j in enumerate(path) if IS_VIDEO[j]]


def test_clips_go_where_the_photo_is_missed_least_never_side_by_side_nor_first_or_last():
    path = fill([0, 1.0, 0.2, 0.1, 2.0, 0], target=2)
    assert clips(path) == [1, 3]  # 2 and 3 lose least, but 2 and 3 are neighbours: 1 next
    assert len(set(path)) == 6  # no clip twice


def test_a_clip_that_fits_too_badly_is_not_forced_in():
    assert clips(fill([0, 9, 9, 0.5, 9, 0], target=3)) == [3]


def test_choruses_first_and_pinned_shots_untouched():
    assert clips(fill([0, 0.6, 0.3, 0.6, 0.6, 0], target=1, lively={3})) == [3]
    assert clips(fill([0, 0.1, 0.2, 0.3, 0.4, 0], target=1, locked={1, 2})) == [3]


def test_target_reached_already_or_none_asked():
    path = fill([0] * 6, target=0)
    assert clips(path) == []


def test_flexible_order_keeps_clips_near_the_photo_they_replace():
    far = np.array([0, 0, 0, 0, 0, 0, 100, 100, 100, 3])  # only clip 9 is near shot 3's photo
    path = fill([0, 0.5, 0.5, 0.1, 0.5, 0], target=1, window=3, day=far)
    assert clips(path) == [3] and path[3] == 9


def test_lively_slots_are_chorus_or_loud_lines():
    lines = [{"section": {"kind": "verse", "mood": "mid"}}, {"section": {"kind": "chorus", "mood": "mid"}},
             {"section": {"kind": "bridge", "mood": "high"}}]
    slots = [{"line_idx": [0]}, {"line_idx": [1]}, {"line_idx": [2]}, {"line_idx": []}]
    assert suggest._lively_slots(slots, lines) == {1, 2}
