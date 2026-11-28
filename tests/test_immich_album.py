"""An album's photos, from Immich 2 (listed in the album) and Immich 3 (searched for)."""
import pytest

from slidesong import immich

ALBUM = "11111111-1111-4111-8111-111111111111"


def _asset(n, kind="IMAGE", **kw):
    return {"id": f"00000000-0000-4000-8000-{n:012d}", "type": kind, "localDateTime": "2026-07-01T10:00:00.000Z", **kw}


@pytest.fixture
def searches(monkeypatch):
    monkeypatch.setattr(immich, "_info", {})
    bodies = []

    def post(path, body):
        assert path == "/search/metadata"
        bodies.append(body)
        page = body["page"]
        return {"assets": {"items": [_asset(page)], "nextPage": "2" if page == 1 else None}}
    monkeypatch.setattr(immich, "_post", post)
    return bodies


def test_immich_3_album_photos_come_from_the_search(monkeypatch, searches):
    monkeypatch.setattr(immich, "_get", lambda path: {"id": ALBUM, "albumName": "Summer", "assetCount": 2})
    assert immich.album_assets(ALBUM) == [_asset(1)["id"], _asset(2)["id"]]
    assert [(b["albumIds"], b["type"]) for b in searches] == [([ALBUM], "IMAGE")] * 2
    assert _asset(1)["id"] in immich._info  # remembered for scoring


def test_immich_2_album_photos_are_the_ones_listed(monkeypatch, searches):
    assets = [_asset(1), _asset(2, "VIDEO"), _asset(3, isTrashed=True)]
    monkeypatch.setattr(immich, "_get", lambda path: {"id": ALBUM, "assets": assets})
    assert immich.album_assets(ALBUM) == [_asset(1)["id"]]
    assert searches == []


def test_an_empty_immich_2_album_is_not_searched(monkeypatch, searches):
    monkeypatch.setattr(immich, "_get", lambda path: {"id": ALBUM, "assets": []})
    assert immich.album_assets(ALBUM) == [] and searches == []
