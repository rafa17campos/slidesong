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
    import hashlib
    state = {k: p.get(k) for k in VIDEO_KEYS}
    state["shots"] = [(s.get("asset"), s.get("clip_start"), s.get("start"), s.get("end"))
                      + ((True,) if s.get("join") else ()) for s in p.get("slots") or []]
    state["subs"] = [bool(l.get("sub")) for l in p.get("lines") or []]
    return hashlib.sha1(json.dumps(state, sort_keys=True, default=str).encode()).hexdigest()[:16]


def plan_reply(pid):
    """An edit's answer when it changes the plan: the plan, with the project's edit_rev (so «Undo» on its
    toast undoes that edit only) and video hash."""
    p = ensure_plan(pid)
    return {**views._plan_out(p["plan"]), "edit_rev": p.get("edit_rev", 0), "video_hash": video_hash(p)}


SHOT_KEYS = ("shot_overrides", "pair_overrides", "move")  # per-shot choices, keyed by the slot a shot starts at


def _next_shot(slots, i):
    j = i + 1
    while j < len(slots) and slots[j].get("join"):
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


def ensure_plan(pid):
    """Audio features (for older projects) + the edit plan, saved in the project. Returns the project.
    A blocked project keeps the plan it was blocked with: rebuilding it with newer code, or while Immich is
    down, could change a finished video (a second photo, a camera move). Under the project's lock: the project
    returned is exactly the one its plan was built from (a render uses both), and no edit is overwritten."""
    with store.lock(pid):
        return _ensure_plan(pid)


def _ensure_plan(pid):
    p = store.load(pid)
    if p.get("frozen") and p.get("plan"):
        return p
    song = p.get("song") or {}
    if song.get("beats") and not song.get("features"):
        feats = analyze.audio_features(store.PROJECTS / pid / song["file"], song["beats"])
        store.update(pid, lambda q: q["song"].update(features=feats))
        p = store.load(pid)
    assets_before = json.dumps(p.get("assets"), sort_keys=True, default=str)
    pl = plan.build(p)
    try:  # with a few images of one's own, repeating them is the idea
        pl["repeats"] = [] if p.get("source") == "own" else repeated_photos(p)
    except Exception as e:  # a warning must never break the plan
        print("repeats:", e)
    same = lambda a, b: json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    if same(p.get("plan"), pl) and json.dumps(p.get("assets"), sort_keys=True, default=str) == assets_before:
        return p  # nothing new: no write (looking at a project must not change it)

    def f(q):
        q["plan"] = pl
        for a, m in p.get("assets", {}).items():  # aspect / faces cached by the planner
            q.setdefault("assets", {}).setdefault(a, {}).update(m)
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
