from slidesong import immich, suggest

from test_history import _project, client  # noqa: F401  (fixture)

A, B, FREE, CLIP = (f"00000000-0000-0000-0000-00000000000{n}" for n in range(4))
SLOTS = [{"asset": A, "start": 0, "end": 3}, {"asset": B, "start": 3, "end": 6}]


def test_pair_taken():
    p = {"slots": SLOTS, "pair_overrides": {"0": "mine", "1": "theirs", "7": "gone"}}
    assert suggest.pair_taken(p, 0) == {A, B, "theirs"}


def test_pair_refuses_videos_and_taken_photos(tmp_path, client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(immich, "_info_one", lambda a: {"type": "VIDEO" if a == CLIP else "IMAGE"})
    pid = _project(tmp_path, slots=SLOTS)

    def put(asset):
        return client.post(f"/api/projects/{pid}/slots/0/pair", json={"asset": asset}).status_code

    assert put(B) == 409 and put(CLIP) == 400
