"""Videos of the project's people: Immich finds faces in a video's preview only, so most videos have nobody named.
The pool takes the videos of the days the people were photographed, and "Change photo" searches videos too."""
import pytest

from slidesong import immich

PEOPLE = [{"id": "nico", "name": "Nico"}, {"id": "lia", "name": "Lía"}]


def item(aid, day, typ="IMAGE"):
    return {"id": aid, "type": typ, "localDateTime": f"{day}T12:00:00.000Z", "originalFileName": aid}


# what Immich holds: photos and videos found by person, and every video
BY_PERSON = {
    ("nico", "IMAGE"): [item("beach", "2025-06-07")],
    ("lia", "IMAGE"): [item("park", "2025-06-28")],
    ("nico", "VIDEO"): [item("named-clip", "2025-06-09", "VIDEO")],
}
ALL_VIDEOS = [item("wedding-clip", "2025-06-07", "VIDEO"), item("lake-clip", "2025-06-28", "VIDEO"),
              item("named-clip", "2025-06-09", "VIDEO"), item("someone-else", "2025-06-15", "VIDEO")]


@pytest.fixture
def asked(monkeypatch):
    monkeypatch.setattr(immich, "_info", {})
    monkeypatch.setattr(immich, "_cand_cache", {})
    monkeypatch.setattr(immich, "_people_cache", {"t": 9e18, "data": PEOPLE})
    monkeypatch.setattr(immich, "vectors", lambda ids: None)
    bodies = []

    def post(path, body):
        bodies.append(body)
        if path == "/search/smart":
            items = ([item("smart-" + body["personIds"][0], "2025-06-07")] if body.get("personIds")
                     else [item("smart-clip", "2025-06-15", "VIDEO")] if body.get("type") == "VIDEO" else [])
        elif body.get("personIds"):
            items = BY_PERSON.get((body["personIds"][0], body["type"]), [])
        else:
            items = ALL_VIDEOS if body.get("type") == "VIDEO" else []
        return {"assets": {"items": items, "nextPage": None}}
    monkeypatch.setattr(immich, "_post", post)
    return bodies


def test_the_pool_takes_the_videos_of_the_days_the_people_were_photographed(asked):
    ids = immich.candidates(["Nico", "Lía"], videos=True)[0]
    assert set(ids) == {"beach", "park", "named-clip", "wedding-clip", "lake-clip"}
    assert "someone-else" not in ids  # a day without them
    assert immich._info["wedding-clip"]["people"] == set()  # nobody named: not taken for a stranger either


def test_without_videos_or_people_nothing_else_is_asked(asked):
    assert set(immich.candidates(["Nico", "Lía"])[0]) == {"beach", "park"}
    assert all(b.get("personIds") for b in asked)
    asked.clear()
    immich.candidates([], "2025-06-01", "2025-06-30", videos=True)
    assert [b["type"] for b in asked] == ["IMAGE", "VIDEO"]  # no people: every video of those dates already


def test_search_adds_the_videos_with_nobody_named(asked):
    assert immich.search("boda", ["Nico", "Lía"], videos=True) == ["smart-nico", "smart-lia", "smart-clip"]
    assert all("type" not in b for b in asked if b.get("personIds"))  # photos and videos of the people


def test_search_of_photos_only_or_of_all_of_them_together_adds_no_unnamed_videos(asked):
    assert immich.search("boda", ["Nico", "Lía"]) == ["smart-nico", "smart-lia"]
    assert all(b["type"] == "IMAGE" for b in asked)
    asked.clear()
    immich.search("boda", ["Nico", "Lía"], videos=True, together=True)
    assert all(b.get("personIds") for b in asked)
