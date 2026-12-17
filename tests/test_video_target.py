"""The "videos" setting is a share to aim at, not only a cap: clips replace the photos whose fit they lose least,
never side by side nor in the first or last shot."""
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


def fill(loss, target, pinned=(), pinned_clips=(), lively=(), days=None, day=DAY, path=None, is_video=IS_VIDEO,
         emb=None):
    path = list(range(6)) if path is None else path
    return suggest._fill_videos(path, scores(loss), is_video, set(pinned), set(pinned_clips), day, set(lively),
                                target, days, emb)


def clips(path, is_video=IS_VIDEO):
    return [i for i, j in enumerate(path) if is_video[j]]


def test_clips_go_where_the_photo_is_missed_least_never_side_by_side_nor_first_or_last():
    path = fill([0, 1.0, 0.2, 0.1, 2.0, 0], target=2)
    assert clips(path) == [1, 3]  # 2 and 3 lose least, but 2 and 3 are neighbours: 1 next
    assert len(set(path)) == 6  # no clip twice
    assert clips(fill([0, 0.1, 0.2, 1.0, 2.0, 0], target=2)) == [1, 3]  # the neighbour on the left blocks too
    assert clips(fill([0.0, 1, 1, 1, 1, 0.0], target=1)) == [1]  # the first and last shots never get one


def test_a_clip_that_fits_too_badly_is_not_forced_in():
    assert clips(fill([0, 9, 9, 0.5, 9, 0], target=3)) == [3]


def test_choruses_first_and_pinned_shots_untouched():
    assert clips(fill([0, 0.6, 0.3, 0.6, 0.6, 0], target=1, lively={3})) == [3]
    assert clips(fill([0, 0.1, 0.2, 0.3, 0.4, 0], target=1, pinned={1, 2})) == [3]


def test_clips_already_there_count_and_keep_their_neighbours_free():
    assert clips(fill([0, 0.1, 0.1, 0.1, 0.1, 0], target=1, path=[0, 1, 6, 3, 4, 5])) == [2]
    assert clips(fill([0, 0.1, 0.1, 0.1, 0.1, 0], target=2, path=[0, 1, 6, 3, 4, 5])) == [2, 4]


def test_a_pinned_clip_outside_the_pool_counts_and_blocks_its_neighbours():
    # shot 2 is pinned to a clip the pool does not hold: its path entry (photo 2) means nothing
    path = fill([0, 0.1, 0.1, 0.1, 0.5, 0], target=2, pinned={2}, pinned_clips={2})
    assert path[2] == 2 and clips(path) == [4]


def test_strict_order_takes_only_clips_between_the_neighbours_photos():
    # pool by date: photos 0, 1, 3, 4, 5, 6, 8; clips at 2 (between shots 0 and 2's photos) and 7 (after shot 4's)
    is_video = np.array([i in (2, 7) for i in range(9)])
    path = [0, 1, 3, 4, 5, 6]
    s = np.zeros((6, 9))
    for i, j in enumerate(path):
        s[i, j] = 5.0
    s[1, 2], s[1, 7] = 4.0, 4.9  # clip 7 fits shot 1 better, but it would break the order
    got = suggest._fill_videos(path, s, is_video, set(), set(), np.arange(9), set(), 1, 0)
    assert got[1] == 2


def test_flexible_order_keeps_clips_near_and_off_the_neighbours_days():
    far = np.array([0, 1, 2, 3, 4, 5, 100, 100, 3, 4])  # clip 8 on shot 3's day, clip 9 on shot 4's
    s = scores([0, 0.5, 0.5, 0.1, 0.5, 0])
    s[3, 9] = 5.0  # clip 9 fits shot 3 best, but it is on its neighbour's day
    path = suggest._fill_videos(list(range(6)), s, IS_VIDEO, set(), set(), far, set(), 1, 3)
    assert clips(path) == [3] and path[3] == 8  # 6 and 7 are too far
    assert clips(fill([0, 0.5, 0.5, 0.1, 0.5, 0], target=1, days=3, day=np.array([0] * 6 + [100] * 4))) == []


def test_no_clip_that_is_the_same_image_as_another_shot():
    vecs = np.eye(10, dtype=np.float32)
    vecs[6] = vecs[1]  # clip 6 is photo 1 again
    path = fill([0, 0.5, 0.5, 0.1, 0.5, 0], target=1, emb=(vecs, np.arange(10)))
    assert clips(path) == [3] and path[3] != 6


def test_target_reached_already_or_none_asked():
    assert clips(fill([0] * 6, target=0)) == []


def test_trim_moves_clips_off_the_edges_and_apart_and_down_to_the_cap():
    s = np.full((6, 10), 1.0)
    path = [6, 1, 7, 8, 4, 9]  # clips at 0, 2, 3, 5
    suggest._trim_videos(path, s, IS_VIDEO, set(), set(), DAY, cap=4)
    assert clips(path) in ([2], [3])
    path = [0, 6, 2, 7, 4, 5]
    suggest._trim_videos(path, s, IS_VIDEO, {3}, {3}, DAY, cap=1)  # the pinned clip counts; the other goes
    assert path[1] in range(6) and path[3] == 7


def test_video_plan_per_setting_and_order():
    assert suggest._video_plan({"videos": "many", "order": "free"}, 68) == (14, 23, None)
    assert suggest._video_plan({"videos": "some", "order": "strict"}, 68) == (5, 10, 0)
    assert suggest._video_plan({"order": "flex", "flex_days": 3}, 50) == (4, 7, 3)
    assert suggest._video_plan({"videos": "off"}, 68)[:2] == (0, 0)
    for m in range(1, 200):  # the target never asks for more than the cap allows
        for mode in ("some", "many"):
            t, c, _ = suggest._video_plan({"videos": mode}, m)
            assert t <= c


def test_lively_slots_are_chorus_or_loud_parts_also_without_a_line(monkeypatch):
    from slidesong import plan
    secs = [{"kind": "verse", "mood": "mid"}, {"kind": "chorus", "mood": "mid"}, {"kind": "bridge", "mood": "high"},
            {"kind": "intro", "mood": "low"}]
    monkeypatch.setattr(plan, "slot_sections", lambda p: secs)
    assert suggest._lively_slots({"slots": [{}] * 4}) == {1, 2}


def test_strict_order_trims_a_clip_for_a_photo_between_the_neighbours():
    is_video = np.array([i == 5 for i in range(12)])
    s = np.zeros((3, 12))
    s[0, 9], s[0, 2] = 4.0, 3.0  # photo 9 fits the first shot better, but it comes after shot 1's photo
    path = suggest._trim_videos([5, 6, 7], s, is_video, set(), set(), np.arange(12), 1, ordered=[0, 1, 2])
    assert path[0] == 2
    assert suggest._trim_videos([5, 6, 7], s, is_video, set(), set(), np.arange(12), 1)[0] == 9  # any order
