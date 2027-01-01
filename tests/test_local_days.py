"""The days of a project, of a burst and of a second photo are the local ones where each photo was taken, though
Immich compares instants in UTC."""
import pytest

from slidesong import immich, plan, scores, suggest

PEOPLE = [{"id": "ana", "name": "Ana"}]
IDS = {n: f"{k:08d}-0000-4000-8000-000000000000" for k, n in enumerate(
    ("new-year", "summer", "next-year", "night-1", "night-2", "evening", "clip-new-year", "clip-next-year", "west"))}


def item(name, local, utc, typ="IMAGE", people=()):
    return {"id": IDS[name], "type": typ, "localDateTime": f"{local}.000Z", "fileCreatedAt": f"{utc}.000Z",
            "originalFileName": f"{name}.jpg", "width": 3000, "height": 4000,
            "people": [{"id": p, "name": "x"} for p in people]}


LIBRARY = [
    item("new-year", "2026-01-01T00:20:00", "2025-12-31T23:20:00"),  # Madrid, an hour ahead of UTC
    item("summer", "2026-07-10T12:00:00", "2026-07-10T10:00:00"),
    item("night-1", "2026-08-15T00:30:00", "2026-08-14T22:30:00"),
    item("night-2", "2026-08-15T00:30:40", "2026-08-14T22:30:40"),
    item("evening", "2026-08-15T20:00:00", "2026-08-15T18:00:00"),
    item("west", "2026-12-31T20:00:00", "2027-01-01T04:00:00"),  # Los Angeles
    item("next-year", "2027-01-01T00:20:00", "2026-12-31T23:20:00"),
    item("clip-new-year", "2026-01-01T00:25:00", "2025-12-31T23:25:00", "VIDEO", ["ana"]),
    item("clip-next-year", "2027-01-01T00:25:00", "2026-12-31T23:25:00", "VIDEO", ["ana"]),
]


def names(ids):
    back = {v: k for k, v in IDS.items()}
    return {back[i] for i in ids}


@pytest.fixture(autouse=True)
def library(monkeypatch):
    for cache in ("_info", "_cand_cache", "_day_cand_cache", "_days_cache"):
        monkeypatch.setattr(immich, cache, {})
    monkeypatch.setattr(immich, "_videos", {"t": 0.0, "items": []})
    monkeypatch.setattr(immich, "_people_cache", {"t": 9e18, "data": PEOPLE})
    monkeypatch.setattr(immich, "vectors", lambda ids: None)

    def post(path, body):
        got = [it for it in LIBRARY if body.get("type") in (None, it["type"])
               and body.get("takenAfter", "") <= it["fileCreatedAt"] <= body.get("takenBefore", "9")]
        return {"assets": {"items": got, "nextPage": None}}
    monkeypatch.setattr(immich, "_post", post)


YEAR = ("2026-01-01", "2026-12-31")


def test_a_year_has_its_first_night_and_not_the_next_ones():
    assert names(immich.candidates(["Ana"], *YEAR)[0]) == {"new-year", "summer", "night-1", "night-2", "evening", "west"}


def test_the_videos_and_the_search_go_by_the_local_day_too():
    pool = names(immich.candidates(["Ana"], *YEAR, videos=True)[0])
    assert "clip-new-year" in pool and "clip-next-year" not in pool
    assert immich.people_days(["Ana"], *YEAR) == {"2026-01-01", "2026-07-10", "2026-08-15", "2026-12-31"}
    found = names(immich.search("fireworks", ["Ana"], *YEAR, videos=True))
    assert {"new-year", "west", "clip-new-year"} <= found and not {"next-year", "clip-next-year"} & found


def test_a_day_and_the_days_around_it_are_different_pools():
    day = immich.candidates(["Ana"], "2026-08-15", "2026-08-15")[0]
    assert names(day) == {"night-1", "night-2", "evening"}
    assert immich.candidates(["Ana"], "2026-08-14", "2026-08-14")[0] == []
    assert names(immich.candidates(["Ana"], "2026-08-14", "2026-08-16")[0]) == {"night-1", "night-2", "evening"}
    assert immich.candidates(["Ana"], "2026-08-15", "2026-08-15")[0] == day


def test_a_photo_taken_after_midnight_has_its_burst_and_its_day(monkeypatch):
    monkeypatch.setattr(immich, "_info_one", lambda a: immich._info.get(a))
    for it in LIBRARY:
        immich._remember(it)
    assert names(suggest.burst_for({"people": ["Ana"]}, IDS["night-1"])) == {"night-1", "night-2"}
    monkeypatch.setattr(scores, "get", lambda ids: {a: {"tags": ["tree"], "faces": []} for a in ids})
    monkeypatch.setattr(plan, "aspect_of", lambda a, m: 0.75)
    monkeypatch.setattr(immich, "asset_meta", lambda ids, people=None: {a: {} for a in ids})
    project = {"people": ["Ana"], "slots": [{"asset": IDS["night-1"]}]}
    assert names(x["id"] for x in plan.partner_candidates(project, 0)) == {"night-2", "evening"}
    used = {IDS["night-1"], IDS["night-2"]}
    assert plan.day_partner(project, project["slots"][0], used) == IDS["evening"]
