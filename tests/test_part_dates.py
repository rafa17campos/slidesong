"""Searching between two days («this part's dates»): the days are the photos' local ones, both included."""
import numpy as np
import pytest

from slidesong import immich, scores, store, suggest


def test_the_range_asked_to_immich_has_a_day_more_on_each_side():
    assert immich.widen("2025-03-01", "2025-03-31") == ("2025-02-28", "2025-04-01")
    assert immich.widen(None, "2025-12-31") == (None, "2026-01-01")


def test_a_photo_counts_by_its_local_day():
    assert immich.taken_between("2025-03-01T00:10:00.000Z", "2025-03-01", "2025-03-31")
    assert immich.taken_between("2025-03-31T23:50:00+00:00", "2025-03-01", "2025-03-31")
    assert not immich.taken_between("2025-04-01T00:10:00.000Z", "2025-03-01", "2025-03-31")
    assert not immich.taken_between(None, "2025-03-01", None)


def test_the_options_ask_a_day_more_and_keep_only_those_days(monkeypatch):
    asked = []

    def post(path, body):
        asked.append((body["takenAfter"][:10], body["takenBefore"][:10]))
        return {"assets": {"nextPage": None, "items": []}}
    monkeypatch.setattr(immich, "_post", post)
    for cache in ("_info", "_cand_cache", "_day_cand_cache"):
        monkeypatch.setattr(immich, cache, {})
    monkeypatch.setattr(suggest, "_all_names", lambda: [])
    monkeypatch.setattr(immich, "vectors", lambda ids: None)
    monkeypatch.setattr(immich, "_people_cache", {"t": 9e18, "data": []})
    p = {"slots": [{"asset": "a", "start": 0, "end": 3}], "people": [], "lines": [], "videos": "off"}
    assert suggest.options_for_slot(p, 0, between=("2024-03-01", "2024-05-12")) == []
    assert asked == [("2024-02-29", "2024-05-13")]


def test_the_options_of_the_album_are_those_of_the_days_too(monkeypatch):
    from datetime import datetime, timezone
    days = {"before": (2024, 2, 29), "in": (2024, 3, 1), "after": (2024, 5, 13)}
    found = (list(days), [datetime(*d, 12, tzinfo=timezone.utc) for d in days.values()], np.zeros(3, bool), None)
    monkeypatch.setattr(immich, "album_assets", lambda a: list(days))
    monkeypatch.setattr(immich, "assets_by_ids", lambda ids: found)
    monkeypatch.setattr(immich, "faces", lambda ids, people=None: {})
    monkeypatch.setattr(immich, "_info", {})
    monkeypatch.setattr(suggest, "_all_names", lambda: [])
    monkeypatch.setattr(suggest.geo, "place_words", lambda latlons: [set() for _ in latlons])
    monkeypatch.setattr(scores, "get", lambda ids: {})
    p = {"slots": [{"asset": "x", "start": 0, "end": 3}], "people": [], "lines": [], "album_id": "al"}
    options = lambda **k: [o["id"] for o in suggest.options_for_slot(p, 0, days=-1, everything=True, **k)]
    assert options(between=("2024-03-01", "2024-05-12")) == ["in"]
    assert sorted(options()) == ["after", "before", "in"]


def test_see_all_keeps_the_photos_of_the_order_chosen():
    from datetime import datetime, timedelta
    dates = [datetime(2021, 1, 1) + timedelta(days=30 * k) for k in range(10)]
    order = list(range(10))
    assert suggest.keep_all(order, dates, dates[2], "new", limit=3) == [7, 8, 9]
    assert suggest.keep_all(order, dates, dates[2], "old", limit=3) == [0, 1, 2]
    assert sorted(suggest.keep_all(order, dates, dates[2], "near", limit=3)) == [1, 2, 3]
    assert suggest.keep_all(order, dates, None, "new", limit=20) == order
    assert sorted(suggest.keep_all(order, dates, None, "near", limit=4)) == [3, 4, 5, 6]  # no photo: the middle


@pytest.fixture
def api(monkeypatch):
    from fastapi.testclient import TestClient
    from slidesong import app as A
    project = {"id": "p", "slots": [{"asset": "a"}], "assets": {}, "excluded": [], "people": []}
    monkeypatch.setattr(store, "load", lambda pid: project)
    return A, TestClient(A.app)


def test_options_get_the_days(api, monkeypatch):
    A, c = api
    got = {}
    monkeypatch.setattr(suggest, "options_for_slot", lambda p, i, *a, **k: got.update(k) or [])
    assert c.post("/api/projects/p/slots/0/options", json={"date_from": "2024-03-01", "date_to": "2024-05-12"}).json() == []
    assert got["between"] == ("2024-03-01", "2024-05-12")
    assert got["order_by"] == "near"
    c.post("/api/projects/p/slots/0/options", json={"all": True, "order": "new"})
    assert got["order_by"] == "new"
    assert c.post("/api/projects/p/slots/0/options", json={"order": "fit"}).status_code == 422
    assert c.post("/api/projects/p/slots/0/options", json={"date_from": "1/3/2024"}).status_code == 422


def test_search_asks_a_day_more_and_keeps_only_those_days(api, monkeypatch):
    A, c = api
    asked = []

    def post(path, body):
        asked.append((body["takenAfter"][:10], body["takenBefore"][:10]))
        return {"assets": {"nextPage": None, "items": [
            {"id": "before", "localDateTime": "2024-02-29T23:00:00.000Z"},
            {"id": "in", "localDateTime": "2024-03-01T00:30:00.000Z"},
            {"id": "after", "localDateTime": "2024-05-13T08:00:00.000Z"}]}}
    monkeypatch.setattr(immich, "_post", post)
    monkeypatch.setattr(immich, "_info", {})
    r = c.get("/api/projects/p/search", params={"q": "playa", "date_from": "2024-03-01", "date_to": "2024-05-12"})
    assert asked == [("2024-02-29", "2024-05-13")]  # a day more, once: not one in each layer
    assert [x["id"] for x in r.json()] == ["in"]
    assert c.get("/api/projects/p/search", params={"q": "x", "date_to": "mayo"}).status_code == 422


def test_search_sorted_by_date_asks_for_more_matches(api, monkeypatch):
    A, c = api
    asked = {}

    def search(q, people, d_from, d_to, limit, **k):
        asked["limit"] = limit
        return [f"a{n}" for n in range(limit)]
    monkeypatch.setattr(immich, "search", search)
    monkeypatch.setattr(immich, "_info", {})
    assert len(c.get("/api/projects/p/search", params={"q": "playa"}).json()) == 60
    assert len(c.get("/api/projects/p/search", params={"q": "playa", "size": 200}).json()) == 200
    assert asked["limit"] == 200
    assert len(c.get("/api/projects/p/search", params={"q": "playa", "size": 5000}).json()) == 200  # clamped
