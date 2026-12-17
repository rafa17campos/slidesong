"""No login: other web sites must not use the API through the browser of someone who can reach it (guard.py), and a
worker client must not choose what the worker reads (worker._items)."""
import json

import pytest
from slidesong import store
from fastapi import HTTPException
from fastapi.testclient import TestClient

from slidesong import guard

LAN = "192.168.1.10:8096"


@pytest.mark.parametrize("headers, ours", [
    ({}, True),  # curl, a script
    ({"sec-fetch-site": "same-origin"}, True),
    ({"sec-fetch-site": "none"}, True),
    ({"sec-fetch-site": "cross-site"}, False),
    ({"sec-fetch-site": "same-site"}, False),  # another app on a sibling name
    # a proxy that renames Host does not matter when the browser says where the request comes from
    ({"sec-fetch-site": "same-origin", "origin": "https://videos.example.com", "host": "app:8096"}, True),
    ({"origin": f"http://{LAN}", "host": LAN}, True),
    ({"origin": "http://nas", "host": "nas:80"}, True),
    ({"origin": "https://evil.example", "host": LAN}, False),
    ({"origin": "null", "host": LAN}, False),  # a sandboxed frame
    ({"origin": "http://192.168.1.10:9999", "host": LAN}, False),  # another app on the same machine
    ({"origin": "http://videos.lan", "host": "app:8096", "x-forwarded-host": "videos.lan"}, True),
])
def test_where_a_change_comes_from(headers, ours):
    assert guard.same_origin(headers) is ours


@pytest.mark.parametrize("host, ok", [
    ("192.168.1.10:8096", True), ("127.0.0.1", True), ("[::1]:8096", True), ("[fd00::2]", True),
    ("localhost:8096", True), ("nas", True), ("nas.local:8096", True), ("videos.lan", True), ("pc.home.arpa", True),
    ("box.tail1234.ts.net", True), ("LOCALHOST.", True),
    ("attacker.example", False), ("192.168.1.10.nip.io", False), ("localhost.example.com", False),
    ("evil.box", False), ("", False),
])
def test_the_names_answered_without_a_list(host, ok):
    assert guard.local_name(guard.host_name(host)) is ok


def test_both_ends_of_a_redirect_are_answered(tmp_path):
    """With SLIDESONG_HOST_REDIRECTS and no list of names: as the app is put together at start."""
    import os
    import subprocess
    import sys
    code = """
from fastapi.testclient import TestClient
from slidesong import app
c = TestClient(app.app)
for host in ("old.example.com", "new.example.com", "other.example.com"):
    print(c.get("/api/config", headers={"host": host}, follow_redirects=False).status_code)
"""
    env = {k: v for k, v in os.environ.items() if k != "SLIDESONG_ALLOWED_HOSTS"}
    env.update(SLIDESONG_HOST_REDIRECTS="Old.example.com=New.example.com:8443", SLIDESONG_DATA=str(tmp_path))
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                       cwd=os.path.dirname(os.path.dirname(__file__)))
    assert [l for l in r.stdout.splitlines() if l.isdigit()] == ["301", "200", "400"], r.stdout + r.stderr


@pytest.fixture
def client(tmp_path, monkeypatch):
    from slidesong import app as A
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    return TestClient(A.app)


def _projects(tmp):
    return list(tmp.iterdir())


def test_another_site_cannot_create_projects(client, tmp_path):
    for headers in ({"origin": "https://evil.example"}, {"sec-fetch-site": "cross-site"}):
        r = client.post("/api/projects", data={"title": "x"}, headers=headers)
        assert r.status_code == 403
    assert _projects(tmp_path) == []
    es = client.post("/api/projects", data={"title": "x"}, headers={"sec-fetch-site": "cross-site", "accept-language": "es"})
    assert es.json()["detail"].startswith("Petición rechazada")
    for headers in ({}, {"origin": "http://testserver"}, {"sec-fetch-site": "same-origin"}):
        assert client.post("/api/projects", data={"title": "x"}, headers=headers).status_code == 200
    assert len(_projects(tmp_path)) == 3
    assert client.get("/api/projects", headers={"origin": "https://evil.example"}).status_code == 200  # reads: CORS


def test_a_name_someone_else_controls_is_refused(client):
    r = client.get("/api/projects", headers={"host": "attacker.example", "accept-language": "es"})
    assert r.status_code == 400 and "«attacker.example»" in r.text and "SLIDESONG_ALLOWED_HOSTS" in r.text
    assert client.get("/api/projects", headers={"host": LAN}).status_code == 200


def test_the_worker_takes_plain_ids_and_no_files_from_a_client():
    from slidesong import worker
    items = [{"id": "1c0d9a7e-5b8f-4a2e-9d3c-7f6e5d4c3b2a", "type": "IMAGE", "image": "/etc/passwd", "faces": []}]
    assert worker._items(json.dumps(items)) == [{"id": items[0]["id"], "type": "IMAGE", "faces": []}]
    for bad in ("../people", "a/b", "x@1", "", "a b", "a" * 65, 7, None):
        with pytest.raises(HTTPException) as e:
            worker._items(json.dumps([{"id": bad}]))
        assert e.value.status_code == 400
    for bad in ("not json", "{}", '["a"]', "[{}]"):
        with pytest.raises(HTTPException):
            worker._items(bad)


def test_a_worker_token_with_other_characters_is_refused_not_an_error(client, monkeypatch):
    from slidesong import remote
    monkeypatch.setattr(remote, "TOKEN", "t")
    r = client.get("/api/assets/1c0d9a7e-5b8f-4a2e-9d3c-7f6e5d4c3b2a/original",
                   headers={"authorization": "Bearer tök".encode("latin-1")})
    assert r.status_code == 401
