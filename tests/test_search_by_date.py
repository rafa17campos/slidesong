"""A text search between dates: Immich is asked for a day more on each side, and what is left out afterwards is made up
for with matches from further down the list."""
import pytest

from slidesong import immich

DAY = "2026-08-15"


@pytest.fixture
def library(monkeypatch):
    """library(items): an Immich that answers with the closest matches first, `size` at a time. Gives the sizes asked."""
    for cache in ("_info", "_cand_cache", "_day_cand_cache", "_days_cache"):
        monkeypatch.setattr(immich, cache, {})
    monkeypatch.setattr(immich, "_videos", {"t": 0.0, "items": []})
    monkeypatch.setattr(immich, "_people_cache", {"t": 9e18, "data": [{"id": "ana", "name": "Ana"}]})

    def fill(items):
        asked = []

        def post(path, body):
            found = [it for it in items if body.get("type") in (None, it["type"])
                     and ("personIds" not in body or "ana" in it["people"])
                     and body.get("takenAfter", "") <= it["localDateTime"] <= body.get("takenBefore", "9")]
            size, page = body["size"], body.get("page", 1)
            if path == "/search/smart":
                asked.append(size)
            more = len(found) > size * page
            return {"assets": {"items": [{**it, "people": [{"id": p, "name": p} for p in it["people"]]}
                                         for it in found[size * (page - 1):size * page]],
                               "nextPage": str(page + 1) if more else None}}
        monkeypatch.setattr(immich, "_post", post)
        return asked
    return fill


def shots(name, day, n, typ="IMAGE", people=("ana",)):
    return [{"id": f"{name}-{k}", "type": typ, "localDateTime": f"{day}T12:00:00.000Z", "people": list(people)}
            for k in range(n)]


@pytest.mark.parametrize("closer", [60, 200, 500])  # matches of the days around that Immich puts first
def test_a_day_has_all_its_matches(library, closer):
    library(shots("before", "2026-08-14", closer) + shots("in", DAY, 40) + shots("after", "2026-08-16", 50))
    assert immich.search("beach", ["Ana"], DAY, DAY) == [f"in-{k}" for k in range(40)]
    assert immich.search("beach", None, DAY, DAY, limit=10) == [f"in-{k}" for k in range(10)]
    assert not any(a.startswith(("before", "after")) for a in immich._info)


def test_it_is_looked_for_up_to_a_point(library):
    asked = library(shots("before", "2026-08-14", 5000) + shots("in", DAY, 5))
    assert immich.search("beach", None, DAY, DAY, limit=60) == []
    assert asked == [250] * immich.SEARCH_PAGES


def test_without_dates_one_page_is_enough(library):
    asked = library(shots("any", DAY, 500))
    assert len(immich.search("beach", None, limit=60)) == 60 and asked == [60]


def test_the_videos_of_their_days_are_found_behind_those_of_other_days(library):
    """Videos with nobody named come if they are of a day the people were photographed: most are not."""
    library(shots("other", "2026-03-01", 200, "VIDEO", people=()) + shots("clip", DAY, 3, "VIDEO", people=())
            + shots("photo", DAY, 1))
    got = immich.search("beach", ["Ana"], videos=True, limit=20)
    assert set(got) == {"photo-0", "clip-0", "clip-1", "clip-2"}
    library(shots("other", "2026-08-16", 200, "VIDEO", people=()) + shots("clip", DAY, 3, "VIDEO", people=())
            + shots("photo", DAY, 1) + shots("photo-after", "2026-08-16", 1))
    immich._days_cache.clear()
    immich._videos["t"] = 0.0
    got = immich.search("beach", ["Ana"], DAY, DAY, videos=True, limit=20)
    assert set(got) == {"photo-0", "clip-0", "clip-1", "clip-2"}
