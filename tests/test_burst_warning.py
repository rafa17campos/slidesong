"""A burst says which of its photos are sensitive, and every warning reaches the page in its language."""
import json

from fastapi.testclient import TestClient

from slidesong import app as A, i18n, immich, scores, suggest
from slidesong import store, views


def test_the_warning_is_in_the_language_of_the_page():
    i18n.use("es")
    try:
        both = suggest.sensitive(["swimwear", "shirtless"])
        assert views._why([{"why": [], "sensitive": both}])[0]["sensitive"] == "sin camiseta / en bañador"
        assert i18n.localize("⚠️ " + both) == "⚠️ sin camiseta / en bañador"  # the shot's stored «why» chip
        assert views._why([{"sensitive": None}])[0]["sensitive"] is None
    finally:
        i18n.use("en")


def test_the_burst_says_which_photos_are_sensitive(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    monkeypatch.setattr(scores, "DB", tmp_path / "scores.sqlite")
    monkeypatch.setattr(scores, "ACTIVE", tmp_path / "scorer.json")
    monkeypatch.setattr(scores, "_active", {"mtime": None, "info": scores.REFERENCE})
    monkeypatch.setattr(immich, "_info", {})
    scores.put([{"id": "a", "aesthetic": 5.0, "tags": ["dog"]}, {"id": "b", "aesthetic": 5.0, "tags": ["swimwear"]}])
    (tmp_path / "proj1").mkdir()
    (tmp_path / "proj1" / "project.json").write_text(json.dumps(
        {"id": "proj1", "slots": [{"asset": "a", "burst": ["a", "b"]}]}))
    got = TestClient(A.app).get("/api/projects/proj1/slots/0/burst", headers={"accept-language": "es"}).json()
    assert [x["sensitive"] for x in got] == [None, "en bañador"]
