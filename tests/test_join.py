"""«Join with the one before»: a shot that lengthens the photo of the shot before it."""
from slidesong import planning, store, suggest
from slidesong import immich, plan

from test_history import _project, client  # noqa: F401  (fixture)

P = [f"00000000-0000-0000-0000-00000000000{n}" for n in range(6)]


def _slots(n, **at):
    return [{"asset": P[k], "start": 3 * k, "end": 3 * k + 3, "lyric": f"l{k}", **at.get(str(k), {})} for k in range(n)]


def test_joined_groups_chain_and_skip_runs_without_photo():
    s = _slots(5)
    s[1].update(join=True, asset=None)
    s[2].update(join=True, asset=None)
    s[4]["asset"] = None
    assert plan.joined_groups(s) == [[0, 1, 2], [3]]
    s[0]["asset"] = None  # the photo they lengthen is gone: the whole run is a gap
    assert plan.joined_groups(s) == [[3]]


def test_build_makes_one_shot_over_the_joined_time(monkeypatch):
    monkeypatch.setattr(immich, "asset_meta", lambda ids, people=None: {a: {"faces": [], "w": 1600, "h": 900} for a in ids})
    monkeypatch.setattr(immich, "vectors", lambda ids: None)
    monkeypatch.setattr(immich, "_info_one", lambda a: {})
    monkeypatch.setattr(plan, "aspect_of", lambda a, m: m.setdefault("aspect", 1.6))
    s = _slots(4)
    s[1].update(join=True, asset=None)
    s[2].update(join=True, asset=None)
    pl = plan.build({"slots": s, "lines": [], "transition_overrides": {"0": "fade"}})
    first, last = pl["shots"]
    assert first["slots"] == [0, 1, 2] and first["photos"] == [0] and (first["start"], first["end"]) == (0, 9)
    assert last["slots"] == [3]
    assert [b["after_slot"] for b in pl["boundaries"]] == [2]  # no cut inside the joined shot
    assert not pl["boundaries"][0].get("override")  # the choice made for the old cut 1|2 waits, unused


def test_join_and_split_through_the_api(tmp_path, client):  # noqa: F811
    pid = _project(tmp_path, slots=_slots(4))
    url = f"/api/projects/{pid}/slots/{{}}/join"
    assert client.post(url.format(0), json={"on": True}).status_code == 404  # nothing before the first one
    r = client.post(url.format(1), json={"on": True}).json()
    assert r["slots"][1]["join"] and r["slots"][1]["asset"] is None and r["slots"][1]["alts"][0] == P[1]
    r = client.post(url.format(2), json={"on": True}).json()  # as many as wanted
    assert [bool(s.get("join")) for s in r["slots"]] == [False, True, True, False]
    assert client.get(f"/api/projects/{pid}").json()["history"]["undo"] == "join shot 3 with the one before"
    r = client.post(url.format(1), json={"on": False}).json()  # split at 2: shot 3 stays with it
    assert r["slots"][1]["asset"] == P[1] and not r["slots"][1].get("join") and r["slots"][2]["join"]
    assert store.load(pid)["slots"][2]["alts"][0] == P[2]


def _known(monkeypatch):  # photos set by hand: Immich knows them, without bursts
    monkeypatch.setattr(immich, "asset_meta", lambda ids, people=None: {a: {} for a in ids})
    monkeypatch.setattr(suggest, "burst_for", lambda p, a: None)


def test_split_does_not_take_a_photo_used_meanwhile(tmp_path, client, monkeypatch):  # noqa: F811
    _known(monkeypatch)
    pid = _project(tmp_path, slots=_slots(3))
    client.post(f"/api/projects/{pid}/slots/1/join", json={"on": True})
    client.post(f"/api/projects/{pid}/slots/2", json={"action": "set", "asset": P[1]})
    r = client.post(f"/api/projects/{pid}/slots/1/join", json={"on": False}).json()
    assert r["slots"][1]["asset"] is None  # no photo of its own left: «Change photo» shows the warning


def test_join_needs_a_photo_before_and_refuses_swaps(tmp_path, client):  # noqa: F811
    s = _slots(3)
    s[0]["asset"] = None
    pid = _project(tmp_path, slots=s)
    assert client.post(f"/api/projects/{pid}/slots/1/join", json={"on": True}).status_code == 409
    client.post(f"/api/projects/{pid}/slots/2/join", json={"on": True})
    assert client.post(f"/api/projects/{pid}/exchange", json={"a": 1, "b": 2}).status_code == 409


def test_a_photo_set_by_hand_splits_the_shot(tmp_path, client, monkeypatch):  # noqa: F811
    _known(monkeypatch)
    pid = _project(tmp_path, slots=_slots(3))
    client.post(f"/api/projects/{pid}/slots/1/join", json={"on": True})
    r = client.post(f"/api/projects/{pid}/slots/1", json={"action": "set", "asset": P[5]}).json()
    assert r["slots"][1]["asset"] == P[5] and not r["slots"][1].get("join")


def test_video_hash_sees_the_join():
    s = _slots(2)
    s[1]["asset"] = None
    before = planning.video_hash({"slots": s})
    s[1]["join"] = True
    assert planning.video_hash({"slots": s}) != before


def test_other_actions_refused_on_a_joined_shot(tmp_path, client):  # noqa: F811
    pid = _project(tmp_path, slots=_slots(3))
    client.post(f"/api/projects/{pid}/slots/1/join", json={"on": True})
    for action in ("reject", "lock", "unlock", "clip"):
        assert client.post(f"/api/projects/{pid}/slots/1", json={"action": action}).status_code == 409
    assert store.load(pid)["slots"][1]["asset"] is None


def test_own_split_avoids_the_image_on_screen_before(tmp_path, client):  # noqa: F811
    s = _slots(4)
    s[2].update(join=True, asset=None, alts=[P[0]])
    s[3].update(join=True, asset=None, alts=[P[0]])
    s[1]["asset"] = P[0]
    pid = _project(tmp_path, slots=s, source="own", images=[P[0], P[4]])
    r = client.post(f"/api/projects/{pid}/slots/3/join", json={"on": False}).json()
    assert r["slots"][3]["asset"] == P[4]  # shots 2-3 show P0 just before


def test_new_pace_keeps_the_joins():
    from slidesong import analyze
    old = _slots(4)
    old[1].update(join=True, asset=None)
    old[2].update(join=True, asset=None)
    new = [{"start": 0, "end": 2}, {"start": 2, "end": 5}, {"start": 5, "end": 9}, {"start": 9, "end": 12}]
    analyze.carry_over(old, new)
    assert [n.get("asset") for n in new][:1] == [P[0]] and [bool(n.get("join")) for n in new] == [False, True, True, False]


def test_suggest_treats_a_joined_run_as_one_shot(monkeypatch):
    from slidesong import suggest
    seen = {}

    def fake(project, progress=None, score_missing=None):
        seen["slots"] = [dict(s) for s in project["slots"]]
        for k, s in enumerate(project["slots"]):
            s.update(asset=P[k], alts=[], why={})
    monkeypatch.setattr(suggest, "_suggest", fake)
    s = _slots(3)
    s[1].update(join=True, asset=None)
    p = {"slots": s}
    suggest.suggest(p)
    assert [(v["start"], v["end"], v["lyric"]) for v in seen["slots"]] == [(0, 6, "l0 l1"), (6, 9, "l2")]
    assert [x["asset"] for x in p["slots"]] == [P[0], None, P[1]] and p["slots"][1]["join"]
