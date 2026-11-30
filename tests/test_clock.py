from slidesong import api_learning, views
"""The page gets timestamps with their offset, also those stored before they had one."""
from datetime import datetime

from slidesong import clock


def _offset(s):
    return datetime.fromisoformat(s).utcoffset()


def test_new_and_old_timestamps_carry_the_offset():
    assert _offset(clock.now()) is not None
    old = "2026-07-01T10:00:00"
    got = clock.aware(old)
    assert _offset(got) is not None and got.startswith(old)
    assert clock.aware(got) == got
    assert clock.aware(None) is None and clock.aware("not a date") == "not a date"


def test_a_project_as_the_page_gets_it():
    at = "2026-07-01T10:00:00"
    p = {"id": "p", "created": at, "updated": at, "frozen": {"at": at}, "renders": [{"file": "a.mp4", "created": at}],
         "exports": [{"file": "a.zip", "created": at}], "jobs": {"render": {"state": "done", "started": at}}}
    q = views.reply(p)
    for got in (q["created"], q["updated"], q["frozen"]["at"], q["renders"][0]["created"], q["exports"][0]["created"],
                q["jobs"]["render"]["started"]):
        assert _offset(got) is not None
    assert "finished" not in q["jobs"]["render"]
    assert p["renders"][0]["created"] == at and p["jobs"]["render"]["started"] == at  # the stored one is not touched


def test_learning_dates_have_the_offset_and_ts_stays_as_stored(monkeypatch):
    from slidesong import learn
    ts = "2026-07-01T00:30:00.123456"
    monkeypatch.setattr(learn, "events", lambda: [{"ts": ts, "project": "p", "slot": 0, "action": "set"}])
    monkeypatch.setattr(learn, "status", lambda: {"updated": "2026-07-01T00:30:00"})
    e = api_learning.api_learning_events()["events"][0]
    assert e["ts"] == ts and _offset(e["when"]) is not None
    assert _offset(api_learning.api_learning()["updated"]) is not None
