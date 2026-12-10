"""A shot's length by hand: the cut to the next shot moves by beats, and a shot splits in two."""
from slidesong import store

from test_history import _project, client  # noqa: F401  (fixture)

P = [f"00000000-0000-0000-0000-00000000000{n}" for n in range(8)]
SONG = {"duration": 12.0, "beats": [k * 0.5 for k in range(25)]}
LINES = [{"text": f"l{k}", "start": 3.0 * k + 0.1, "end": 3.0 * k + 2.5} for k in range(4)]


def _slots(n):
    return [{"asset": P[k], "start": 3.0 * k, "end": 3.0 * k + 3, "line_idx": [k], "lyric": f"l{k}"} for k in range(n)]


def _cut(client, pid, i, beats):  # noqa: F811
    return client.post(f"/api/projects/{pid}/slots/{i}/cut", json={"beats": beats})


def test_moving_the_cut_lengthens_one_shot_and_shortens_the_next(tmp_path, client):  # noqa: F811
    pid = _project(tmp_path, slots=_slots(4), song=SONG, lines=LINES)
    r = _cut(client, pid, 1, 1).json()
    assert (r["slots"][1]["end"], r["slots"][2]["start"]) == (6.5, 6.5)
    assert r["slots"][1]["cut"] and r["slots"][2]["cut"]
    r = _cut(client, pid, 1, 1).json()  # two taps on the same control: one undo step
    assert r["slots"][1]["end"] == 7.0
    assert client.get(f"/api/projects/{pid}").json()["history"]["undo"] == "change the length of shot 2"
    client.post(f"/api/projects/{pid}/undo")
    assert store.load(pid)["slots"][1]["end"] == 6.0
    r = _cut(client, pid, 1, -2).json()
    assert r["slots"][1]["end"] == 5.0 and r["slots"][2]["start"] == 5.0


def test_the_cut_keeps_both_shots_long_enough(tmp_path, client):  # noqa: F811
    pid = _project(tmp_path, slots=_slots(4), song=SONG, lines=LINES)
    assert _cut(client, pid, 3, 1).status_code == 409  # the last one ends with the song
    assert _cut(client, pid, 1, -4).status_code == 200  # 1 s is still a shot
    assert _cut(client, pid, 1, -1).status_code == 409
    assert _cut(client, pid, 1, 8).status_code == 200 and _cut(client, pid, 1, 1).status_code == 409


def test_a_video_shot_does_not_outlast_its_video(tmp_path, client):  # noqa: F811
    assets = {P[0]: {"video": True, "duration": 3.2}}
    pid = _project(tmp_path, slots=_slots(4), song=SONG, lines=LINES, assets=assets)
    assert _cut(client, pid, 0, 1).status_code == 409
    assert _cut(client, pid, 0, -1).status_code == 200  # shorter is always fine


def test_the_cut_of_joined_shots_is_at_the_end_of_the_run(tmp_path, client):  # noqa: F811
    s = _slots(4)
    s[1].update(join=True, asset=None)
    pid = _project(tmp_path, slots=s, song=SONG, lines=LINES)
    r = _cut(client, pid, 0, 1).json()
    assert r["slots"][0]["end"] == 3.0 and r["slots"][1]["end"] == 6.5 and r["slots"][2]["start"] == 6.5


def test_lines_follow_the_moved_cut(tmp_path, client):  # noqa: F811
    pid = _project(tmp_path, slots=_slots(4), song=SONG, lines=LINES)
    r = _cut(client, pid, 0, 4).json()  # most of line 2 is now sung over shot 1
    assert r["slots"][0]["line_idx"] == [0, 1] and r["slots"][1]["lyric_cont"]


def test_split_halves_the_shot_on_a_beat_and_gives_the_new_half_an_alternative(tmp_path, client):  # noqa: F811
    s = _slots(3)
    s[1]["alts"] = [P[0], P[5]]  # P[0] is on screen elsewhere
    pid = _project(tmp_path, slots=s, song=SONG, lines=LINES,
                   shot_overrides={"0": "zoom_in", "1": "pan", "2": "zoom_out"}, move={"2": 0.5},
                   transition_overrides={"0": "fade", "1": "cut", "2": "flash"})
    r = client.post(f"/api/projects/{pid}/slots/1/split").json()
    assert [(x["start"], x["end"]) for x in r["slots"]] == [(0, 3), (3, 4.5), (4.5, 6), (6, 9)]
    assert r["slots"][1]["asset"] == P[1] and r["slots"][2]["asset"] == P[5] and not r["slots"][2]["locked"]
    p = store.load(pid)
    assert p["shot_overrides"] == {"0": "zoom_in", "1": "pan", "3": "zoom_out"} and p["move"] == {"3": 0.5}
    assert p["transition_overrides"] == {"0": "fade", "2": "cut", "3": "flash"}  # the cut after shot 2 is now after 3
    assert client.get(f"/api/projects/{pid}").json()["history"]["undo"] == "cut shot 2 in two"
    client.post(f"/api/projects/{pid}/undo")
    assert len(store.load(pid)["slots"]) == 3 and store.load(pid)["transition_overrides"]["1"] == "cut"


def test_split_prefers_a_line_that_starts_inside_the_shot(tmp_path, client):  # noqa: F811
    s = [{"asset": P[0], "start": 0.0, "end": 8.0}, {"asset": P[1], "start": 8.0, "end": 12.0}]
    lines = [{"text": "a", "start": 0.1, "end": 2}, {"text": "b", "start": 5.1, "end": 7}]
    pid = _project(tmp_path, slots=s, song=SONG, lines=lines)
    r = client.post(f"/api/projects/{pid}/slots/0/split").json()
    assert r["slots"][0]["end"] == 5.0 and r["slots"][1]["line_idx"] == [1]
    assert r["slots"][1]["asset"] is None  # nothing spare: the next suggestion fills it


def test_split_refuses_joined_and_too_short_shots(tmp_path, client):  # noqa: F811
    s = _slots(4)
    s[1].update(join=True, asset=None)
    s[2]["end"] = s[3]["start"] = 7.5
    pid = _project(tmp_path, slots=s, song=SONG, lines=LINES)
    assert client.post(f"/api/projects/{pid}/slots/0/split").status_code == 409
    assert client.post(f"/api/projects/{pid}/slots/1/split").status_code == 409
    assert client.post(f"/api/projects/{pid}/slots/2/split").status_code == 409


def test_a_joined_shot_shortens_past_its_last_slot(tmp_path, client):  # noqa: F811
    s = _slots(4)
    s[1].update(join=True, asset=None, end=4.5)
    s[2]["start"] = 4.5
    pid = _project(tmp_path, slots=s, song=SONG, lines=LINES)  # shot 1: 0-4.5 s, its joined part 3-4.5 s
    r = _cut(client, pid, 0, -2).json()  # ends at 3.5: the cut inside it moves so its parts keep 1 s
    assert [(x["start"], x["end"]) for x in r["slots"][:3]] == [(0, 2.5), (2.5, 3.5), (3.5, 9)]
    assert _cut(client, pid, 0, -3).status_code == 200  # 2 s: two parts of 1 s
    assert _cut(client, pid, 0, -1).status_code == 409


def test_the_next_shot_can_be_a_joined_one_too(tmp_path, client):  # noqa: F811
    s = _slots(4)
    s[2].update(join=True, asset=None)  # shot 2: slots 1-2, 3-9 s
    pid = _project(tmp_path, slots=s, song=SONG, lines=LINES)
    r = _cut(client, pid, 0, 7).json()  # shot 1 ends at 6.5: the cut inside shot 2 moves to 7.5
    assert [(x["start"], x["end"]) for x in r["slots"][:3]] == [(0, 6.5), (6.5, 7.5), (7.5, 9)]


def test_a_longer_video_shot_moves_its_chosen_part_earlier_if_needed(tmp_path, client):  # noqa: F811
    s = _slots(4)
    s[0]["clip_start"] = 2.0
    pid = _project(tmp_path, slots=s, song=SONG, lines=LINES, assets={P[0]: {"video": True, "duration": 6.0}})
    r = _cut(client, pid, 0, 1).json()  # 3.5 s from 2.0 would end at 5.5: still fits
    assert r["slots"][0]["clip_start"] == 2.0
    r = _cut(client, pid, 0, 3).json()  # 5 s: from 1.0
    assert r["slots"][0]["clip_start"] == 1.0


def test_no_song_no_cut(tmp_path, client):  # noqa: F811
    pid = _project(tmp_path, slots=_slots(4), lines=LINES)
    assert _cut(client, pid, 0, -1).json()["detail"] == "Analyze the song first"


def test_split_drops_the_diptych_with_the_shot_that_was_next(tmp_path, client):  # noqa: F811
    pid = _project(tmp_path, slots=_slots(3), song=SONG, lines=LINES, shot_overrides={"1": "diptych_next"})
    client.post(f"/api/projects/{pid}/slots/1/split")
    assert not store.load(pid).get("shot_overrides")


def test_split_takes_no_burst_photo_the_project_avoids(tmp_path, client, monkeypatch):  # noqa: F811
    from slidesong import scores
    monkeypatch.setattr(scores, "get", lambda ids: {P[6]: {"tags": ["swimwear"]}})
    s = _slots(3)
    s[1]["burst"] = [P[1], P[6], P[7]]
    pid = _project(tmp_path, slots=s, song=SONG, lines=LINES, shirtless="avoid")
    assert client.post(f"/api/projects/{pid}/slots/1/split").json()["slots"][2]["asset"] == P[7]
