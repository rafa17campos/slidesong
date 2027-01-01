import json

import pytest

from slidesong import learn

REAL_CUE_SNAPSHOTS = learn._cue_snapshots


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "EVENTS", tmp_path / "feedback.jsonl")
    monkeypatch.setattr(learn, "DATA", tmp_path)
    monkeypatch.setattr(learn, "_cue_snapshot", lambda project, i: {"words": []})
    monkeypatch.setattr(learn, "_cue_snapshots", lambda project: [{"words": []} for _ in project["slots"]])
    return learn


def _p(pid="p1", locked=False):
    return {"id": pid, "slots": [{"asset": "a", "alts": ["x", "y"], "locked": locked},
                                 {"asset": "b", "alts": ["z"], "locked": False}]}


def test_final_renders_log_each_agreement_once(log):
    log.log_accepted(_p())
    log.log_accepted(_p())  # a second final render of the same edit
    assert [(e["slot"], e["new"]) for e in log.events() if e["action"] == "accept"] == [(0, "a"), (1, "b")]


def test_bootstrap_does_not_repeat_a_photo_put_by_hand(log):
    log.log(_p(), 0, "set", new="a", old="x", source="alts")  # put by hand (and so pinned)
    assert log.bootstrap([_p(locked=True)]) == 0


def test_forget_by_time_leaves_other_projects_alone(log):
    log.log(_p("A"), 0, "set", new="a", old="x")
    since = log.now()
    log.log(_p("B"), 0, "set", new="a", old="x")
    log.log(_p("A"), 1, "set", new="b", old="z")
    assert log.forget("A", since) == 1
    assert [(e["project"], e["slot"]) for e in log.events()] == [("A", 0), ("B", 0)]


def test_a_correction_still_there_is_not_brought_back_twice(log):
    log.log(_p("A"), 0, "set", new="a", old="x")
    log.log(_p("A"), 1, "set", new="b", old="z")
    first, second = taught = log.events()
    gone = []
    log.forget("A", second["ts"], gone)
    assert gone == [second]
    for _ in range(2):  # the same redo answered twice
        log.bring_back("A", [first, *gone])
        assert log.events() == taught


def test_a_damaged_line_does_not_break_the_log(log):
    log.log(_p(), 0, "set", new="a", old="x")
    with open(log.EVENTS, "a") as f:
        f.write('{"ts": "2026-11-21T1')  # a write cut short
    assert len(log.events()) == 1 and log.corrections() == 1


def test_dedupe_cleans_an_old_log(log):
    ev = lambda **k: {"ts": "t", "project": "p1", "slot": 0, "new": "a", **k}
    lines = [ev(action="accept", source="final"), ev(action="accept", source="final"),
             ev(action="set", source="alts"), ev(action="set", source="fijada"), ev(action="reject", new=None)]
    log.EVENTS.write_text("".join(json.dumps(e) + "\n" for e in lines))
    assert log.dedupe() == 2
    assert [(e["action"], e.get("source")) for e in log.events()] == [("accept", "final"), ("set", "alts"), ("reject", None)]


def test_an_old_log_is_cleaned_once_on_its_own(log, monkeypatch):
    monkeypatch.setattr(learn, "STATUS", log.DATA / "learning.json")
    ev = lambda **k: {"ts": "t", "project": "p1", "slot": 0, "new": "a", **k}
    lines = [ev(action="accept", source="pin"), ev(action="set", source="pinned"), ev(action="reject", new=None)]
    log.EVENTS.write_text("".join(json.dumps(e) + "\n" for e in lines))
    monkeypatch.setattr(learn, "_deduped", False)  # a process that has not looked at the log yet
    assert log.corrections() == 1  # the pinned import that repeats the 📌 is gone, from the file too
    assert len(log.EVENTS.read_text().splitlines()) == 2
    with open(log.EVENTS, "a") as f:
        f.write(json.dumps(ev(action="set", source="pinned")) + "\n")
    assert log.corrections() == 2  # once per process: not read and rewritten on every look
    monkeypatch.setattr(learn, "_deduped", False)
    assert log.learn()["corrections"] == 1


def test_a_new_version_does_not_teach_the_same_thing_twice(log):
    original = {**_p("orig", locked=True)}
    version = {**_p("orig-v2", locked=True), "lineage": "orig"}
    assert log.bootstrap([original]) == 1
    assert log.bootstrap([version]) == 0  # same pinned photo, same shot, same family
    log.log_accepted({**_p("orig"), "slots": [{"asset": "a"}, {"asset": "b"}]})
    log.log_accepted({**version, "slots": [{"asset": "a"}, {"asset": "b"}]})
    assert sum(1 for e in log.events() if e["action"] == "accept") == 1  # shot 0 was corrected (pinned import)


def test_a_correction_follows_its_shot_when_an_earlier_one_is_split(log):
    def proj(n):
        return {"id": "p1", "slots": [{"asset": f"a{k}", "start": 3.0 * k, "end": 3.0 * k + 3} for k in range(n)]}
    log.log(proj(3), 2, "reject", old="gone")  # shot 3 (6-9 s) got another photo after «don't use»
    later = proj(3)
    later["slots"].insert(1, {"asset": "new", "start": 1.5, "end": 3.0})  # shot 1 cut in two: shot 3 is now 4th
    later["slots"][0]["end"] = 1.5
    log.log_accepted(later)
    assert sorted(e["new"] for e in log.events() if e["action"] == "accept") == ["a0", "a1", "new"]


def test_bootstrap_does_not_repeat_a_pinned_suggestion(log):
    log.log(_p(), 0, "accept", new="a", shown=["x", "y"], source="pin")  # 📌 on the suggested photo
    assert log.bootstrap([_p(locked=True)]) == 0
    assert log.corrections() == 0
    log.log(_p(), 0, "set", new="a", old="x", source="pinned")  # imported by an older bootstrap
    assert log.dedupe() == 1 and log.corrections() == 0


def test_final_render_works_out_the_cues_once(log, monkeypatch):
    calls = []
    monkeypatch.setattr(log.immich, "people", lambda n: [])
    monkeypatch.setattr(log.suggest, "slot_cues", lambda slots, *a: calls.append(1) or [{"words": set()} for _ in slots])
    monkeypatch.setattr(log, "_cue_snapshots", REAL_CUE_SNAPSHOTS)
    log.log_accepted({"id": "p1", "slots": [{"asset": f"a{k}"} for k in range(6)]})
    assert len(calls) == 1 and sum(1 for e in log.events() if e["action"] == "accept") == 6
