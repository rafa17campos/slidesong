"""Searching between two days («this part's dates»): the days are the photos' local ones, both included."""
from slidesong import suggest


def test_the_range_asked_to_immich_has_a_day_more_on_each_side():
    assert suggest.widen("2025-03-01", "2025-03-31") == ("2025-02-28", "2025-04-01")
    assert suggest.widen(None, "2025-12-31") == (None, "2026-01-01")


def test_a_photo_counts_by_its_local_day():
    assert suggest.taken_between("2025-03-01T00:10:00.000Z", "2025-03-01", "2025-03-31")
    assert suggest.taken_between("2025-03-31T23:50:00+00:00", "2025-03-01", "2025-03-31")
    assert not suggest.taken_between("2025-04-01T00:10:00.000Z", "2025-03-01", "2025-03-31")
    assert not suggest.taken_between(None, "2025-03-01", None)
