"""Several people in "Change photo": photos with any of them (the default) or only with all of them."""
import pytest

from slidesong import immich

PEOPLE = [{"id": "nico", "name": "Nico"}, {"id": "lia", "name": "Lía"}, {"id": "lia2", "name": "Lía"}]


@pytest.fixture
def asked(monkeypatch):
    monkeypatch.setattr(immich, "_info", {})
    monkeypatch.setattr(immich, "_cand_cache", {})
    monkeypatch.setattr(immich, "_people_cache", {"t": 9e18, "data": PEOPLE})
    monkeypatch.setattr(immich, "vectors", lambda ids: None)
    groups = []

    def post(path, body):
        groups.append(body.get("personIds"))
        return {"assets": {"items": [], "nextPage": None}}
    monkeypatch.setattr(immich, "_post", post)
    return groups


def test_any_of_them_searches_each_person_on_their_own(asked):
    immich.candidates(["Nico", "Lía"])
    assert asked == [["nico"], ["lia"], ["lia2"]]


def test_together_searches_all_of_them_at_once_with_either_of_a_repeated_name(asked):
    immich.candidates(["Nico", "Lía"], together=True)
    assert asked == [["lia", "nico"], ["lia2", "nico"]]
    asked.clear()
    immich.search("beach", ["Nico", "Lía"], together=True)
    assert asked == [["lia", "nico"], ["lia2", "nico"]]


def test_together_with_an_unknown_name_finds_nothing(asked):
    assert immich.candidates(["Nico", "Nobody"], together=True)[0] == []
    assert immich.search("beach", ["Nico", "Nobody"], together=True) == []
    assert asked == []


def test_one_day_pools_do_not_push_the_project_pool_out(asked, monkeypatch):
    monkeypatch.setattr(immich, "_day_cand_cache", {})
    immich.candidates(["Nico"], "2025-01-01", "2025-12-31")  # the project's pool
    for d in range(1, 11):  # the edit plan looking for same-day partners
        immich.candidates(["Nico"], f"2025-06-{d:02d}", f"2025-06-{d:02d}")
    asked.clear()
    immich.candidates(["Nico"], "2025-01-01", "2025-12-31")
    immich.candidates(["Nico"], "2025-06-03", "2025-06-03")
    assert asked == []
