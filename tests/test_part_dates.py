"""Searching between two days («this part's dates»): the days are the photos' local ones, both included."""
import pytest

from slidesong import suggest


def test_the_range_asked_to_immich_has_a_day_more_on_each_side():
    assert suggest.widen("2025-03-01", "2025-03-31") == ("2025-02-28", "2025-04-01")
    assert suggest.widen(None, "2025-12-31") == (None, "2026-01-01")


def test_a_photo_counts_by_its_local_day():
    assert suggest.taken_between("2025-03-01T00:10:00.000Z", "2025-03-01", "2025-03-31")
    assert suggest.taken_between("2025-03-31T23:50:00+00:00", "2025-03-01", "2025-03-31")
    assert not suggest.taken_between("2025-04-01T00:10:00.000Z", "2025-03-01", "2025-03-31")
    assert not suggest.taken_between(None, "2025-03-01", None)


@pytest.fixture
def api(monkeypatch):
    from fastapi.testclient import TestClient
    from slidesong import app as A
    project = {"id": "p", "slots": [{"asset": "a"}], "assets": {}, "excluded": [], "people": []}
    monkeypatch.setattr(A, "load", lambda pid: project)
    return A, TestClient(A.app)


def test_options_get_the_days(api, monkeypatch):
    A, c = api
    got = {}
    monkeypatch.setattr(A.suggest, "options_for_slot", lambda p, i, *a, **k: got.update(k) or [])
    assert c.post("/api/projects/p/slots/0/options", json={"date_from": "2024-03-01", "date_to": "2024-05-12"}).json() == []
    assert got["between"] == ("2024-03-01", "2024-05-12")
    assert c.post("/api/projects/p/slots/0/options", json={"date_from": "1/3/2024"}).status_code == 422


def test_search_asks_a_day_more_and_keeps_only_those_days(api, monkeypatch):
    A, c = api
    asked = {}

    def search(q, people, d_from, d_to, **k):
        asked.update(range=(d_from, d_to))
        return ["before", "in", "after"]
    monkeypatch.setattr(A.immich, "search", search)
    monkeypatch.setattr(A.immich, "_info", {"before": {"date": "2024-02-29T23:00:00.000Z"},
                                             "in": {"date": "2024-03-01T00:30:00.000Z"},
                                             "after": {"date": "2024-05-13T08:00:00.000Z"}})
    r = c.get("/api/projects/p/search", params={"q": "playa", "date_from": "2024-03-01", "date_to": "2024-05-12"})
    assert asked["range"] == ("2024-02-29", "2024-05-13")
    assert [x["id"] for x in r.json()] == ["in"]
    assert c.get("/api/projects/p/search", params={"q": "x", "date_to": "mayo"}).status_code == 422
