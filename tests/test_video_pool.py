"""Videos of the project's people: Immich finds faces in a video's preview only, so most videos have nobody named.
The pool takes those of the days the people were photographed (never those where it named only other people), and
"Change photo" searches videos too."""
import pytest

from slidesong import immich, store, suggest

PEOPLE = [{"id": "nico", "name": "Nico"}, {"id": "lia", "name": "Lía"}, {"id": "ana", "name": "Ana"}]


def item(aid, local, typ="IMAGE", people=(), utc=None):
    """`local`: the local time where it was taken; `utc`: Immich's fileCreatedAt (the same instant by default)."""
    return {"id": aid, "type": typ, "localDateTime": f"{local}.000Z", "fileCreatedAt": f"{utc or local}.000Z",
            "originalFileName": aid, "people": [{"id": p, "name": "x"} for p in people]}


PHOTOS = {"nico": [item("beach", "2025-06-07T11:00:00")], "lia": [item("park", "2025-06-28T09:00:00")]}
VIDEOS = [
    item("wedding-clip", "2025-06-07T18:30:00", "VIDEO"),  # same local day as Nico's photo, another hour
    item("lake-clip", "2025-06-28T20:00:00", "VIDEO"),
    item("named-clip", "2025-06-09T10:00:00", "VIDEO", ["nico"]),
    item("same-day-as-named", "2025-06-09T19:00:00", "VIDEO"),
    item("someone-else", "2025-06-07T19:00:00", "VIDEO", ["ana"]),  # Nico's day, but Immich named Ana only
    item("ana-elsewhere", "2025-06-20T19:00:00", "VIDEO", ["ana"]),
    item("other-day", "2025-06-15T12:00:00", "VIDEO"),
    # 23:30 local on the 8th is the 7th in UTC: Nico was photographed on the 7th (local), so it is not that day
    item("late-next-day", "2025-06-08T00:30:00", "VIDEO", utc="2025-06-07T22:30:00"),
    item("both", "2025-07-01T12:00:00", "VIDEO", ["nico", "lia"]),
    item("after-both", "2025-07-01T18:00:00", "VIDEO"),  # the day of a video with both of them
]


@pytest.fixture
def asked(monkeypatch):
    monkeypatch.setattr(immich, "_info", {})
    monkeypatch.setattr(immich, "_cand_cache", {})
    monkeypatch.setattr(immich, "_days_cache", {})
    monkeypatch.setattr(immich, "_videos", {"t": 0.0, "items": []})
    monkeypatch.setattr(immich, "_people_cache", {"t": 9e18, "data": PEOPLE})
    monkeypatch.setattr(immich, "vectors", lambda ids: None)
    bodies = []

    def post(path, body):
        bodies.append((path, body))
        if path == "/search/smart":
            if body.get("personIds"):
                items = [item("smart-" + body["personIds"][0], "2025-06-07T12:00:00")]
            elif body.get("type") == "VIDEO":
                items = [item("wedding-clip", "2025-06-07T18:30:00", "VIDEO"),
                         item("other-day", "2025-06-15T12:00:00", "VIDEO"),
                         item("someone-else", "2025-06-07T19:00:00", "VIDEO"),
                         item("named-clip", "2025-06-09T10:00:00", "VIDEO")]
            else:
                items = [item("anybody", "2025-06-07T12:00:00")]  # no person filter at all
        elif body.get("type") == "VIDEO":
            assert body.get("withPeople") and not body.get("personIds")  # one listing of every video
            items = VIDEOS
        else:
            ids = body.get("personIds") or []
            items = PHOTOS.get(ids[0], []) if len(ids) == 1 else []  # no photo has both of them
        return {"assets": {"items": items, "nextPage": None}}
    monkeypatch.setattr(immich, "_post", post)
    return bodies


def test_the_pool_takes_the_videos_of_the_days_the_people_were_photographed(asked):
    ids = immich.candidates(["Nico", "Lía"], videos=True)[0]
    assert set(ids) == {"beach", "park", "named-clip", "both", "wedding-clip", "lake-clip", "same-day-as-named",
                        "after-both", "someone-else"}
    assert immich._info["named-clip"]["people"] == {"Nico"}
    assert immich._info["both"]["people"] == {"Nico", "Lía"}
    assert immich._info["wedding-clip"]["people"] == set()  # nobody named: not taken for a stranger either


def test_a_video_of_their_day_where_immich_named_only_others_comes_as_a_strangers(asked):
    ids = immich.candidates(["Nico"], videos=True)[0]
    assert "someone-else" in ids and immich._info["someone-else"]["people"] == {"Ana"}  # suggest.Pool: stranger
    assert "ana-elsewhere" not in ids and "late-next-day" not in ids and "other-day" not in ids


def test_together_takes_only_videos_with_all_of_them(asked):
    assert set(immich.candidates(["Nico", "Lía"], videos=True, together=True)[0]) == {"both"}  # not after-both


def test_the_library_is_listed_once_for_every_pool(asked):
    immich.candidates(["Nico"], videos=True)
    immich.candidates(["Lía"], "2025-06-01", "2025-06-30", videos=True)
    assert sum(1 for _, b in asked if b.get("type") == "VIDEO") == 1


def test_the_date_range_applies_to_the_videos_as_immich_would(asked):
    ids = immich.candidates(["Nico", "Lía"], "2025-06-01", "2025-06-30", videos=True)[0]
    assert "both" not in ids and "named-clip" in ids


def test_without_videos_or_people(asked):
    assert set(immich.candidates(["Nico", "Lía"])[0]) == {"beach", "park"}
    assert all(b.get("type") == "IMAGE" for _, b in asked)
    asked.clear()
    ids = immich.candidates([], "2025-06-01", "2025-06-30", videos=True)[0]
    assert {"someone-else", "other-day", "wedding-clip"} <= set(ids)  # no people: every video of those dates


def test_search_adds_the_unnamed_videos_of_the_people_days(asked):
    got = immich.search("boda", ["Nico", "Lía"], videos=True)
    assert got == ["smart-nico", "smart-lia", "wedding-clip", "someone-else", "named-clip"]  # not other-day
    assert all("type" not in b for p, b in asked if p == "/search/smart" and b.get("personIds"))


def test_search_of_photos_only_or_together_or_unknown_people_adds_no_unnamed_videos(asked):
    assert immich.search("boda", ["Nico", "Lía"]) == ["smart-nico", "smart-lia"]
    assert all(b["type"] == "IMAGE" for _, b in asked)
    asked.clear()
    immich.search("boda", ["Nico", "Lía"], videos=True, together=True)
    assert all(b.get("personIds") for _, b in asked)
    assert immich.search("boda", ["Nobody"], videos=True) == []


@pytest.fixture
def api(monkeypatch):
    from fastapi.testclient import TestClient
    from slidesong import app as A
    project = {"id": "p", "slots": [{"asset": "a", "start": 0, "end": 4}], "assets": {}, "excluded": [],
               "people": ["Nico"], "videos": "many"}
    monkeypatch.setattr(store, "load", lambda pid: project)
    got = {}
    monkeypatch.setattr(immich, "search", lambda *a, **k: got.update(k) or ["photo", "short", "long"])
    monkeypatch.setattr(immich, "album_assets", lambda album_id: ["photo"])
    return project, TestClient(A.app), got


def test_the_chooser_search_asks_for_videos_unless_none_fit(api):
    project, c, got = api
    c.get("/api/projects/p/search", params={"q": "boda"})
    assert got["videos"] is True
    c.get("/api/projects/p/search", params={"q": "boda", "slot": 0, "pair": True})
    assert got["videos"] is False  # a second photo is never a clip
    c.get("/api/projects/p/search", params={"q": "boda", "slot": 0, "days": -1})
    assert got["videos"] is False  # the project's album holds photos only
    project["videos"] = "off"
    c.get("/api/projects/p/search", params={"q": "boda"})
    assert got["videos"] is False


def test_clips_too_short_for_the_shot_come_last(api, monkeypatch):
    project, c, got = api
    monkeypatch.setattr(immich, "_info", {"photo": {}, "short": {"duration": 4.5}, "long": {"duration": 30.0}})
    ranked = [{"id": "short", "video": True, "rank": 0}, {"id": "photo", "rank": 1},
              {"id": "long", "video": True, "rank": 2}]
    monkeypatch.setattr(suggest, "rank_for_slot", lambda p, i, ids, faces=None: ranked)
    out = c.get("/api/projects/p/search", params={"q": "boda", "slot": 0}).json()
    assert [x["id"] for x in out] == ["photo", "long", "short"]  # 4.5 s < the 4 s shot + 1 s of margin
    assert [x["rank"] for x in out] == [0, 1, 2]
