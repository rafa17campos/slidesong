"""Place names need the GeoNames dump, downloaded the first time: without internet, photos go without them."""
import threading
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


def _offline(req, timeout=None):
    raise urllib.error.URLError("no network")


def test_a_retry_in_flight_keeps_nobody_waiting(monkeypatch, tmp_path):
    monkeypatch.setattr(geo, "DATA", tmp_path)
    monkeypatch.setattr(geo, "_db", None)
    monkeypatch.setattr(geo, "_failed", {"at": 0.0})  # offline long ago: the next call tries again
    started, release = threading.Event(), threading.Event()

    def slow(req, timeout=None):
        started.set()
        release.wait(5)
        return _offline(req)
    monkeypatch.setattr(geo.urllib.request, "urlopen", slow)
    t = threading.Thread(target=geo.place_words, args=([(40.4, -3.7)],))
    t.start()
    assert started.wait(5)
    done = threading.Event()
    threading.Thread(target=lambda: (geo.place_words([(40.4, -3.7)]), done.set())).start()
    assert done.wait(1)  # the other caller goes on without place names
    release.set()
    t.join(5)


def test_a_corrupt_download_is_fetched_again(monkeypatch, tmp_path):
    monkeypatch.setattr(geo, "DATA", tmp_path)
    monkeypatch.setattr(geo, "_db", None)
    monkeypatch.setattr(geo, "_failed", {"at": None})
    monkeypatch.setattr(geo.urllib.request, "urlopen", _offline)
    (tmp_path / "admin1CodesASCII.txt").write_text("ES.29\tMadrid\n")
    (tmp_path / "admin2Codes.txt").write_text("ES.29.M\tProvincia de Madrid\n")
    (tmp_path / "cities500.zip").write_bytes(b"cut short")
    assert geo.place_words([(40.4, -3.7)]) == [set()]
    assert not (tmp_path / "cities500.zip").exists() and (tmp_path / "admin2Codes.txt").exists()
