"""The edit plan of a project and what derives from it: whether a video is up to date, its subtitles,
photos used twice."""
import json
from datetime import datetime


from . import analyze, immich, own, plan, suggest
from . import store, views


def repeated_photos(p):
    ids = sorted({s["asset"] for s in p.get("slots", []) if s.get("asset")})
    E = immich.vectors(ids)
    vecs = {a: E[k] for k, a in enumerate(ids) if E is not None and E[k].any()} if E is not None else None
    dates, dups = {}, {}
    for a in ids:
        inf = immich._info_one(a) or {}
        if inf.get("date"):
            dates[a] = datetime.fromisoformat(str(inf["date"])[:19])
        dups[a] = inf.get("duplicateId")
    return suggest.repeats(p.get("slots", []), dates, vecs, dups)


VIDEO_KEYS = ("shot_overrides", "pair_overrides", "transition_overrides", "move", "captions", "title_overlay",
              "subtitles", "motion")


def video_hash(p):
    """A fingerprint of everything that changes the video, to tell whether a render is up to date
    (undoing back to the rendered state makes it up to date again; settings for the next suggestion do not count)."""
    return _hash(p, subtitle_lines(p))


def _hash(p, subs):
    import hashlib
    state = {k: p.get(k) for k in VIDEO_KEYS}
    state["shots"] = [(s.get("asset"), s.get("clip_start"), s.get("start"), s.get("end"))
                      + ((True,) if s.get("join") else ()) for s in p.get("slots") or []]
    state["subs"] = subs
    return hashlib.sha1(json.dumps(state, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _old_video_hash(p):
    """video_hash as it was before it knew the text and times of the subtitles: only which lines had one."""
    return _hash(p, [bool(l.get("sub")) for l in p.get("lines") or []])


def video_hash_now(p):
    """What the page compares with the last video's `vhash`: video_hash, or the old one if that video has it and
    nothing it knew of changed."""
    last = (p.get("renders") or [{}])[0].get("vhash")
    return last if last and last == _old_video_hash(p) else video_hash(p)


def set_lines(p, lines):
    """Other lyric lines (a new song, a new analysis). Before, the videos that are up to date by the old hash get the
    one that knows the text and times of the subtitles, so they show as outdated if those do change."""
    old = _old_video_hash(p)
    for r in p.get("renders") or []:
        if r.get("vhash") == old:
            r["vhash"] = video_hash(p)
    p["lines"] = lines


def plan_reply(pid, rev=None):
    """An edit's answer when it changes the plan: the plan, with the edit's edit_rev `rev` (so «Undo» on its
    toast undoes that edit only: refused if another one came after) and the video hash of that plan."""
    p = ensure_plan(pid)
    return {**views._plan_out(p["plan"]), "edit_rev": p.get("edit_rev", 0) if rev is None else rev,
            "video_hash": video_hash_now(p)}


# per-shot choices, keyed by the slot a shot starts at; tied to its photo (a swap, a new pace take them along)
SHOT_KEYS = ("shot_overrides", "pair_overrides", "move")


def _next_shot(slots, i):
    """The slot of the shot after the one at slot i, as the plan pairs them (plan.joined_groups): slots joined to
    the one before and slots without photo are not shots."""
    j = i + 1
    while j < len(slots) and (slots[j].get("join") or not slots[j].get("asset")):
        j += 1
    return j


def reslot(p, old, new):
    """New shots for the song (another pace, a new analysis): the photos chosen go to the new shots at the same
    moments (analyze.carry_over) and their choices (framing, movement, second photo) go with them; a choice whose
    photo did not make it is dropped. Transitions are automatic again."""
    moved = {}
    analyze.carry_over(old, new, moved)
    p["slots"] = new
    p["transition_overrides"] = {}
    if p.get("source") == "own":
        own.spread(p)
    for key in SHOT_KEYS:
        out = {}
        for k, v in (p.get(key) or {}).items():
            i = int(k) if str(k).isdigit() else None
            j = moved.get(i)
            if j is None or new[j].get("asset") != old[i].get("asset"):  # own images: spread may have changed it
                continue
            if v == "diptych_next" and moved.get(_next_shot(old, i)) != _next_shot(new, j):
                continue  # it was with the shot after it, which is no longer next to it
            out[str(j)] = v
        if out or key in p:
            p[key] = out


# what the plan is not made from: written by jobs and renders, the plan itself, and what it caches of the photos
NOT_PLAN_INPUTS = ("plan", "assets", "jobs", "renders", "exports", "updated")
PLAN_TRIES = 3


def _inputs(p):
    return json.dumps({k: v for k, v in p.items() if k not in NOT_PLAN_INPUTS}, sort_keys=True, default=str)


def ensure_plan(pid):
    """Audio features (for older projects) + the edit plan, saved in the project. Returns the project.
    A blocked project keeps the plan it was blocked with: rebuilding it with newer code, or while Immich is
    down, could change a finished video (a second photo, a camera move).
    The plan is built without the project's lock (it asks Immich, which may take its time) from what the project
    was, and stored under it only if nothing it was made from changed meanwhile; else it is made again (the last
    time under the lock). The project returned is exactly the one its plan was built from (a render uses both),
    and no edit is overwritten."""
    for _ in range(PLAN_TRIES):
        p = store.load(pid)
        if p.get("frozen") and p.get("plan"):
            return p
        was = _inputs(p)
        built = _build(pid, p)
        with store.lock(pid):
            if _inputs(store.load(pid)) == was:
                return _store(pid, p, *built)
    with store.lock(pid):  # edits kept landing while it was made
        p = store.load(pid)
        if p.get("frozen") and p.get("plan"):
            return p
        return _store(pid, p, *_build(pid, p))


def _build(pid, p):
    """(plan, audio features made now) for project `p`, which gets the photo facts the planner looked up."""
    song = p.get("song") or {}
    feats = None
    if song.get("beats") and not song.get("features"):
        feats = song["features"] = analyze.audio_features(store.PROJECTS / pid / song["file"], song["beats"])
    pl = plan.build(p)
    try:  # with a few images of one's own, repeating them is the idea
        pl["repeats"] = [] if p.get("source") == "own" else repeated_photos(p)
    except Exception as e:  # a warning must never break the plan
        print("repeats:", e)
    return pl, feats


def _store(pid, p, pl, feats):
    """Store what `_build` made (under the project's lock, with nothing it was made from changed)."""
    q = store.load(pid)
    if q.get("frozen"):  # blocked before it had a plan: made every time, as it is not written to
        return {**p, "plan": pl}
    same = lambda a, b: json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    assets = json.loads(json.dumps(q.get("assets") or {}, default=str))
    for a, m in (p.get("assets") or {}).items():  # aspect / faces cached by the planner
        assets.setdefault(a, {}).update(m)
    if not feats and same(q.get("plan"), pl) and same(q.get("assets") or {}, assets):
        return q  # nothing new: no write (looking at a project must not change it)

    def f(r):
        r["plan"] = pl
        if feats:
            r["song"]["features"] = feats
        for a, m in (p.get("assets") or {}).items():
            r.setdefault("assets", {}).setdefault(a, {}).update(m)
    return store.update(pid, f, touch=False)


def subtitle_lines(p):
    """The lyric lines to show as subtitles: [{start, end, text}] (all, only the 💬 ones, or none)."""
    mode = p.get("subtitles") or "off"
    lines = [l for l in p.get("lines") or [] if l.get("start") is not None and l.get("text")]
    if mode == "off" or not lines:
        return []
    if mode == "some":
        lines = [l for l in lines if l.get("sub")]
    dur = (p.get("song") or {}).get("duration") or 1e9
    starts = sorted(l["start"] for l in p.get("lines") or [] if l.get("start") is not None)
    out = []
    for l in lines:
        a = max(0.0, l["start"] - 0.1)
        nxt = next((s for s in starts if s > l["start"] + 0.05), dur)
        b = min(max((l.get("end") or a) + 0.4, a + 1.0), nxt - 0.15, dur)  # the next one starts at nxt - 0.1
        if b > a + 0.3:
            out.append({"start": round(a, 3), "end": round(b, 3), "text": l["text"]})
    return out


def slot_lines(p, i):
    """Indices of the lyric lines a shot shows."""
    s = p["slots"][i]
    if s.get("line_idx"):
        return list(s["line_idx"])
    return [k for k, l in enumerate(p.get("lines") or []) if l.get("text") and l.get("text") == s.get("lyric")
            and l.get("start") is not None and s["start"] - 1 <= l["start"] < s["end"]]
