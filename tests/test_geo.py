"""Place names need the GeoNames dump, downloaded the first time: without internet, photos go without them."""
import urllib.error

from slidesong import geo


def test_offline_leaves_place_names_out_and_tries_again_later(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(geo, "DATA", tmp_path)
    monkeypatch.setattr(geo, "_db", None)
    monkeypatch.setattr(geo, "_failed", {"at": None})
    asked = []

    def offline(req, timeout=None):
        asked.append(req.full_url)
        raise urllib.error.URLError("no network")
    monkeypatch.setattr(geo.urllib.request, "urlopen", offline)
    assert geo.place_words([(40.4, -3.7), None]) == [set(), set()]
    assert geo.place_words([(40.4, -3.7)]) == [set()]
    assert len(asked) == 1  # not again right away
    assert capsys.readouterr().out.count("place names unavailable") == 1
    geo._failed["at"] -= geo.RETRY_S
    assert geo.place_words([(40.4, -3.7)]) == [set()]
    assert len(asked) == 2 and "unavailable" not in capsys.readouterr().out  # said once
