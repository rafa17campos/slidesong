"""The second photo the plan adds on its own: never one that shows something sensitive, nor one that might."""
from datetime import datetime, timezone

import numpy as np
import pytest

from slidesong import immich, insights, plan, remote, scores

PHOTO = {"w": 3000, "h": 4000, "date": "2026-08-15T12:00:00", "type": "IMAGE"}


@pytest.fixture
def pair(monkeypatch):
    """pair(analysis of the other photo) -> the second photo found in the burst and the one found in the day."""
    when = datetime(2026, 8, 15, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(immich, "_info", {"a": PHOTO, "b": PHOTO})
    monkeypatch.setattr(immich, "_info_one", lambda a: PHOTO)
    monkeypatch.setattr(immich, "candidates", lambda *a, **k: (["a", "b"], [when] * 2, np.zeros(2, bool), None))
    monkeypatch.setattr(plan, "aspect_of", lambda a, m: 0.75)
    monkeypatch.setattr(insights, "URL", "")

    def go(record):
        monkeypatch.setattr(scores, "get", lambda ids: {"b": record} if record else {})
        project = {"assets": {"b": {"faces": []}}}
        shot = {"asset": "a", "burst": ["a", "b"]}
        return plan.burst_partner(project, shot, {"a"}, {}), plan.day_partner(project, shot, {"a"})
    return go


def test_a_photo_not_analysed_yet_waits(pair, monkeypatch):
    monkeypatch.setattr(remote, "URL", "http://gpu.test")
    monkeypatch.setattr(remote, "TOKEN", "t")
    assert pair(None) == (None, None)
    assert pair({"aesthetic": 5.0}) == (None, None)  # scores, but no tags yet
    assert pair({"aesthetic": 5.0, "tags": ["swimwear"]}) == (None, None)
    assert pair({"aesthetic": 5.0, "tags": ["dog"]}) == ("b", "b")


def test_without_photo_analysis_nothing_is_waited_for(pair, monkeypatch):
    monkeypatch.setattr(remote, "URL", "")
    assert pair(None) == ("b", None)
