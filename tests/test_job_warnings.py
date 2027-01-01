"""What a job that ended well leaves said: every text, in the language of the page, until the job runs again."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from slidesong import app, jobs, remote, store

ML = "Immich's machine learning did not answer: the photos were chosen without comparing them with the lyrics"
LOST = "Photos left out of the export because they could not be downloaded: {n}"
ES = ["El aprendizaje automático de Immich no respondió: las fotos se han elegido sin compararlas con la letra",
      "Fotos que faltan en la exportación porque no se han podido descargar: 2"]


@pytest.fixture
def project(tmp_path, monkeypatch):
    """project(stored jobs) makes one; run(what the job does) runs one on it; seen() is the page's job, in Spanish."""
    monkeypatch.setattr(store, "PROJECTS", tmp_path)
    monkeypatch.setattr(remote, "health", lambda: None)
    (tmp_path / "proj1").mkdir()

    def make(stored):
        (tmp_path / "proj1" / "project.json").write_text(json.dumps({"id": "proj1", "title": "t", "jobs": stored}))

    def run(fn):
        jobs.run_job("proj1", "export", fn)
        for _ in range(500):
            if "proj1" not in store.running:
                return
            time.sleep(0.01)
        raise AssertionError("the job did not end")

    def seen():
        r = TestClient(app.app).get("/api/projects/proj1", headers={"accept-language": "es"})
        return r.json()["jobs"]["export"]
    make.run, make.seen = run, seen
    return make


def test_every_warning_is_kept_and_translated_and_a_clean_run_clears_them(project):
    project({})

    def two(progress):
        progress.warn(ML)
        progress.warn(LOST.format(n=2))
        progress.warn(ML)  # once is enough
    project.run(two)
    assert project.seen()["state"] == "done" and project.seen()["warnings"] == ES
    project.run(lambda progress: None)
    assert project.seen()["state"] == "done" and project.seen()["warnings"] == []


def test_a_single_warning_stored_before_still_shows(project):
    project({"export": {"state": "done", "warning": ML}})
    assert project.seen()["warnings"] == ES[:1]
    project.run(lambda progress: None)
    assert project.seen()["warnings"] == []
