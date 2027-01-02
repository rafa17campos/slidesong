"""API: the storyboard: each shot's photo, framing, transition, caption and subtitle, and the photos to
choose from."""
import threading
import time
import uuid
from typing import Literal

from fastapi import Form, HTTPException, Query
from pydantic import BaseModel, Field

from . import analyze, immich, insight, learn, plan, render, scores, suggest
from .i18n import tr
from fastapi import APIRouter
from . import planning, store, views

router = APIRouter()


class SlotChange(BaseModel):
    asset: str | None = None
    action: str  # set | reject | lock | unlock
    why: list[str] | None = None  # reasons shown in the UI (from the swap dialog)
    source: str | None = None     # where the photo was picked: alts | options | search | immich
    shown: list[str] | None = None  # other options that were on screen (for learning)
    clip_start: float | None = None  # action "clip": where the video segment starts (None = centre)
    expect: str | None = None  # the photo the user saw in the shot: refuse if it changed meanwhile (double tap)


class Shown(BaseModel):
    a: str | None = None
    b: str | None = None


class Exchange(BaseModel):
    a: int
    b: int
    expect: Shown | None = None  # the photos the user saw in both shots: refuse if they changed (a double tap)


PHOTO_KEYS = ("asset", "clip_start", "burst", "burst_best", "why", "alts")  # travel with the photo


@router.post("/api/projects/{pid}/exchange")
def api_exchange(pid: str, x: Exchange):
    """Swap the photos of two shots. The photo's own choices go with it (camera move, amount of movement,
    second photo, video segment); the lyric, timing and transitions stay with the shot. Both end up pinned."""
    if x.a == x.b:
        raise HTTPException(400, tr("It's the same shot"))
    was = {}

    def f(p):
        slots = p.get("slots") or []
        if not (0 <= x.a < len(slots) and 0 <= x.b < len(slots)):
            raise HTTPException(404, tr("That shot doesn't exist"))
        sa, sb = slots[x.a], slots[x.b]
        if sa.get("join") or sb.get("join"):
            raise HTTPException(409, tr("That shot continues the photo of the one before"))
        if x.expect and (sa.get("asset"), sb.get("asset")) != (x.expect.a, x.expect.b):
            raise HTTPException(409, tr("The photos of those shots had already changed"))
        was.update(a=sa.get("asset"), b=sb.get("asset"))
        for k in PHOTO_KEYS:
            va, vb = sa.pop(k, None), sb.pop(k, None)
            if vb is not None:
                sa[k] = vb
            if va is not None:
                sb[k] = va
        sa["locked"], sb["locked"] = bool(sa.get("asset")), bool(sb.get("asset"))
        for key in planning.SHOT_KEYS:  # the photo's own choices
            d = p.get(key) or {}
            va, vb = d.pop(str(x.a), None), d.pop(str(x.b), None)
            if vb is not None:
                d[str(x.a)] = vb
            if va is not None:
                d[str(x.b)] = va
            if d:
                p[key] = d
    result = store.update(pid, f, undo=f"swap shots {x.a + 1} and {x.b + 1}")
    pa, pb = was["a"], was["b"]
    try:  # each shot: the user preferred the other photo over the one it had
        if pa and pb:
            learn.log(result, x.a, "set", new=pb, old=pa, source="exchange")
            learn.log(result, x.b, "set", new=pa, old=pb, source="exchange")
    except Exception as e:
        print("feedback log failed:", e)
    return views.reply(result)


@router.post("/api/projects/{pid}/slots/{i}")
def api_slot(pid: str, i: int, c: SlotChange):
    if c.asset and not immich.UUID_RE.match(c.asset):
        raise HTTPException(400)
    p = store.load(pid)
    mine = p.get("source") == "own"
    if mine and c.action == "set" and c.asset not in (p.get("images") or []):
        raise HTTPException(404, tr("That image is not in this project"))
    if c.asset and c.asset not in p.get("assets", {}):
        meta = immich.asset_meta([c.asset], p.get("people"))
        if not meta:
            raise HTTPException(404, tr("Can't find that photo in Immich (is it another user's?)"))
    else:
        meta = {}

    before = p["slots"][i].get("asset") if 0 <= i < len(p.get("slots", [])) else None
    shown_alts = list(p["slots"][i].get("alts", [])) if 0 <= i < len(p.get("slots", [])) else []
    new_burst = None
    if not mine and c.action == "set" and c.asset and 0 <= i < len(p.get("slots", [])) and c.asset not in p["slots"][i].get("burst", []):
        try:  # a photo picked by hand keeps the 🎞️ burst picker
            new_burst = suggest.burst_for(p, c.asset)
        except Exception as e:
            print("burst lookup failed:", e)

    def f(p):
        if not 0 <= i < len(p["slots"]):
            raise HTTPException(404)
        s = p["slots"][i]
        if c.expect is not None and s.get("asset") != c.expect:
            raise HTTPException(409, tr("The photo of that shot had already changed"))
        if s.get("join") and c.action != "set":  # it has no photo of its own (setting one splits it)
            raise HTTPException(409, tr("That shot continues the photo of the one before"))
        p.setdefault("assets", {}).update(meta)
        used = {x.get("asset") for x in p["slots"]}
        if c.action == "set":
            s.pop("join", None)  # a photo of its own: no longer the one before lengthened
            if c.asset not in s.get("burst", []):  # another moment: its own burst (looked up above)
                s.pop("burst_best", None)
                if new_burst:
                    s["burst"] = new_burst
                else:
                    s.pop("burst", None)
            if s.get("asset") and s["asset"] != c.asset and s["asset"] not in s.get("alts", []):
                s.setdefault("alts", []).insert(0, s["asset"])
            s["alts"] = [a for a in s.get("alts", []) if a != c.asset]
            if s.get("asset") != c.asset:
                s.pop("clip_start", None)
            s["asset"], s["locked"] = c.asset, True
            if c.why:
                s.setdefault("why", {})[c.asset] = c.why[:8]
        elif c.action == "reject":
            # "No usar" (reject): excluded from this project; the next free alternative takes its place
            bad = s.get("asset")
            if bad and bad not in p["excluded"]:
                p["excluded"].append(bad)
            alts = [a for a in s.get("alts", []) if a not in p["excluded"] and a not in used]
            s["alts"] = [a for a in s.get("alts", []) if a != bad]
            s["asset"] = alts[0] if alts else None
            s.pop("burst", None)
            s.pop("burst_best", None)
            s.pop("clip_start", None)
            if alts:
                s["alts"].remove(alts[0])
            s["locked"] = False
        elif c.action == "clip":  # which part of a video clip is used
            if c.clip_start is None:
                s.pop("clip_start", None)
            else:
                s["clip_start"] = round(max(0.0, float(c.clip_start)), 2)
        elif c.action == "unlock":
            s["locked"] = False
        elif c.action == "lock":
            s["locked"] = True
        else:
            raise HTTPException(400)
    label = {"set": "change the photo of shot {n}", "reject": "don't use the photo of shot {n}",
             "clip": "choose the video clip of shot {n}", "lock": "pin the photo of shot {n}",
             "unlock": "unpin the photo of shot {n}"}.get(c.action, "change shot {n}")
    result = store.update(pid, f, undo=label.format(n=i + 1), key=f"clip:{i}" if c.action == "clip" else None)
    try:  # every correction teaches the suggestion (learn.py)
        if c.action == "set" and c.asset != before:
            learn.log(result, i, "set", new=c.asset, old=before,
                      shown=[a for a in (c.shown or []) if a != c.asset], source=c.source)
        elif c.action == "reject" and before:
            learn.log(result, i, "reject", old=before, shown=shown_alts[:3], source="no-usar")
        elif c.action == "lock" and before:  # pinning a suggested photo = the suggestion was right
            learn.log(result, i, "accept", new=before, shown=[a for a in shown_alts[:3] if a != before], source="pin")
    except Exception as e:
        print("feedback log failed:", e)
    return views.reply(result)


class JoinToggle(BaseModel):
    on: bool


@router.post("/api/projects/{pid}/slots/{i}/join")
def api_slot_join(pid: str, i: int, t: JoinToggle):
    """Join a shot with the one before (on): the photo before lasts through this shot's time too, as one shot.
    Joins chain (join 5 to 4, then 6 to 5: one photo for 4-6). Splitting (off) starts a new shot here; the shots
    joined after it stay with it. A split shot gets back its own photo if no other shot took it meanwhile."""
    def f(p):
        slots = p.get("slots") or []
        if not 0 < i < len(slots):
            raise HTTPException(404, tr("That shot doesn't exist"))
        s = slots[i]
        if t.on:
            if s.get("join"):
                return
            h = i - 1
            while h > 0 and slots[h].get("join"):
                h -= 1
            if not slots[h].get("asset"):
                raise HTTPException(409, tr("The shot before has no photo"))
            if s.get("asset"):  # kept as its first alternative, for when it is split again
                s["alts"] = [s["asset"]] + [a for a in s.get("alts", []) if a != s["asset"]]
            for k in ("burst", "burst_best", "clip_start"):
                s.pop(k, None)
            s.update(asset=None, locked=False, join=True)
        else:
            if not s.pop("join", None):
                return
            s.update(asset=_spare_photo(p, i), locked=False)
    label = "join shot {n} with the one before" if t.on else "split shot {n} from the one before"
    return views.reply(store.update(pid, f, undo=label.format(n=i + 1)))


def _spare_photo(p, i, extra=()):
    """A photo for shot i, which has none of its own (split from the one before): its first alternative not used
    elsewhere (then `extra`), taken out of its alternatives. Own images may repeat, only not next to each other."""
    slots, s = p["slots"], p["slots"][i]
    if p.get("source") == "own":
        h, j = i - 1, i + 1  # the photos on screen just before and just after this run
        while h > 0 and slots[h].get("join"):
            h -= 1
        while j < len(slots) and slots[j].get("join"):
            j += 1
        near = {slots[h].get("asset")} | ({slots[j].get("asset")} if j < len(slots) else set())
        pool = [a for a in s.get("alts", []) + (p.get("images") or []) if a not in near]
    else:
        used = {x.get("asset") for x in slots}
        bad = set(p.get("excluded") or [])
        pool = [a for a in [*s.get("alts", []), *extra] if a and a not in used and a not in bad]
    a = pool[0] if pool else None
    s["alts"] = [x for x in s.get("alts", []) if x != a]
    return a


def _not_sensitive(p, ids):
    """The photos among `ids` the project doesn't ask to avoid (swimwear, shirtless…): alternatives were already
    chosen with that in mind, a burst was not."""
    if (p.get("shirtless") or "show") == "show" or not ids:
        return list(ids)
    have = scores.get(list(ids))
    return [a for a in ids if suggest.harmless(have.get(a))]


CUT_MIN = 1.0  # seconds a shot keeps at least when the cut after it moves or it is split


def _run(slots, i):
    """First and last slot of the shot slot i belongs to (slots joined with the one before make one shot)."""
    h, j = i, i
    while h > 0 and slots[h].get("join"):
        h -= 1
    while j + 1 < len(slots) and slots[j + 1].get("join"):
        j += 1
    return h, j


def _spread(bounds):
    """The cuts of one shot, first start to last end, after one end moved: the cuts inside it (slots joined with
    the one before, the same photo on both sides, so not seen) move so each slot keeps CUT_MIN. None if the shot
    is too short for that."""
    b, n = list(bounds), len(bounds) - 1
    if b[-1] - b[0] < n * CUT_MIN - 1e-6:
        return None
    for k in range(1, n):
        b[k] = max(b[k], b[k - 1] + CUT_MIN)
    for k in range(n - 1, 0, -1):
        b[k] = min(b[k], b[k + 1] - CUT_MIN)
    return b


def _beats(p):
    song = p.get("song") or {}
    bt = sorted(float(b) for b in song.get("beats") or [])
    return bt or [k * 0.5 for k in range(int((song.get("duration") or 0) * 2) + 1)]


def _clip_len(p, s):
    """How long the video of a slot is (None: a photo, or not known)."""
    m = (p.get("assets") or {}).get(s.get("asset")) or {}
    return float(m["duration"]) if m.get("video") and m.get("duration") else None


def _shift(p, i):
    """A slot was inserted after slot i: per-shot choices of the later shots move with them. The transition after
    slot i is now after the new one (the end of the shot that was split)."""
    for key, first in (("shot_overrides", i + 1), ("pair_overrides", i + 1), ("move", i + 1),
                       ("transition_overrides", i)):
        d = p.get(key)
        if d:
            p[key] = {str(int(k) + 1) if int(k) >= first else k: v for k, v in d.items()}


class CutMove(BaseModel):
    beats: int = Field(ge=-8, le=8)  # > 0: the shot ends later (the next one starts later), < 0: earlier


@router.post("/api/projects/{pid}/slots/{i}/cut")
def api_slot_cut(pid: str, i: int, c: CutMove):
    """Lengthen or shorten a shot by moving the cut to the next one a number of beats: the next shot gets shorter
    or longer as much. Every slot keeps at least CUT_MIN, and a video shot lasts no longer than its video (the part
    chosen with «Start here» moves earlier if it no longer fits). Shots cut by hand are made again when the pace
    changes or the song is analysed again."""
    def f(p):
        slots = p.get("slots") or []
        if not 0 <= i < len(slots):
            raise HTTPException(404, tr("That shot doesn't exist"))
        if not (p.get("song") or {}).get("duration"):
            raise HTTPException(409, tr("Analyze the song first"))
        h, j = _run(slots, i)
        if j + 1 >= len(slots):
            raise HTTPException(409, tr("The last shot ends with the song"))
        if not c.beats:
            return
        e = _run(slots, j + 1)[1]
        t = slots[j]["end"]
        bt = _beats(p)
        steps = [x for x in bt if x > t + 0.05] if c.beats > 0 else [x for x in reversed(bt) if x < t - 0.05]
        if len(steps) < abs(c.beats):
            raise HTTPException(409, tr("The cut can't move any further"))
        t = round(steps[abs(c.beats) - 1], 3)
        mine = _spread([slots[k]["start"] for k in range(h, j + 1)] + [t])
        nxt = _spread([t] + [slots[k]["end"] for k in range(j + 1, e + 1)])
        if mine is None or nxt is None:
            raise HTTPException(409, tr("The shot can't be shorter") if mine is None
                                else tr("The next shot can't be shorter"))
        grows, length = (slots[h], t - slots[h]["start"]) if c.beats > 0 else (slots[j + 1], slots[e]["end"] - t)
        d = _clip_len(p, grows)
        if d is not None and length > d + 0.05:
            raise HTTPException(409, tr("The video isn't longer than that"))
        if d is not None and grows.get("clip_start") is not None and grows["clip_start"] + length > d:
            grows["clip_start"] = round(max(0.0, d - length), 2)  # the chosen part, as late as still fits
        for k, x in zip(range(h, e + 2), mine + nxt[1:]):
            if k > h:
                slots[k - 1]["end"] = round(x, 3)
            if k <= e:
                slots[k]["start"] = round(x, 3)
        slots[j]["cut"] = slots[j + 1]["cut"] = True
        analyze.assign_lines(slots, p.get("lines") or [])
    return views.reply(store.update(pid, f, undo=f"change the length of shot {i + 1}", key=f"cut:{i}"))


@router.post("/api/projects/{pid}/slots/{i}/split")
def api_slot_split(pid: str, i: int):
    """Split a shot in two at the beat nearest its middle (on a line that starts near there, if any): the first
    half keeps the photo, the second gets one of its alternatives (or of its burst, unless the project avoids it),
    or none until the next suggestion. A shot of several joined ones is split with «Split» on them instead."""
    def f(p):
        slots = p.get("slots") or []
        if not 0 <= i < len(slots):
            raise HTTPException(404, tr("That shot doesn't exist"))
        if _run(slots, i) != (i, i):
            raise HTTPException(409, tr("Separate the joined shots first"))
        s = slots[i]
        a, b = s["start"], s["end"]
        lo, hi, mid = a + CUT_MIN, b - CUT_MIN, (a + b) / 2
        if hi < lo:
            raise HTTPException(409, tr("The shot is too short to split"))
        bt = [x for x in _beats(p) if lo <= x <= hi]
        snap = analyze.make_snap(bt, b) if bt else (lambda x: x)
        starts = [snap(l["start"]) for l in p.get("lines") or []
                  if l.get("start") is not None and lo <= snap(l["start"]) <= hi]
        t = round(min(starts or bt or [mid], key=lambda x: abs(x - mid)), 3)
        new = {"start": t, "end": b, "cut": True, "locked": False, "alts": list(s.get("alts") or [])}
        s.update(end=t, cut=True)
        slots.insert(i + 1, new)
        _shift(p, i)
        so = p.get("shot_overrides") or {}
        if so.get(str(i)) == "diptych_next":  # it was with the shot after it, which is no longer next to it
            so.pop(str(i))
        burst = [x for x in s.get("burst") or [] if x != s.get("asset")]
        new["asset"] = _spare_photo(p, i + 1, extra=_not_sensitive(p, burst))
        analyze.assign_lines(slots, p.get("lines") or [])
    return views.reply(store.update(pid, f, undo=f"cut shot {i + 1} in two"))


@router.get("/api/projects/{pid}/slots/{i}/burst")
def api_burst(pid: str, i: int):
    """The photos of the same moment as the shot's photo, in time order, with quality hints and the best marked."""
    p = store.load(pid)
    if not 0 <= i < len(p.get("slots", [])):
        raise HTTPException(404)
    s = p["slots"][i]
    if s.get("asset") and not s.get("burst"):  # older picks: look the burst up now and remember it
        b = suggest.burst_for(p, s["asset"])
        if b:
            with store.lock(pid):  # only if that shot still shows that photo (the shots may have changed meanwhile)
                q = store.load(pid)  # looking at a project is no change to it, and a blocked one is never written to
                if not q.get("frozen") and i < len(q.get("slots") or []) and q["slots"][i].get("asset") == s["asset"]:
                    q["slots"][i]["burst"] = b
                    store.save(q, touch=False)
            s["burst"] = b
    ids = [a for a in s.get("burst", []) if a not in set(p.get("excluded", [])) or a == s.get("asset")]
    have = scores.get(ids)
    out = []
    for a in ids:
        q, hints = suggest.burst_quality(have.get(a), p.get("people") or [])
        inf = immich._info.get(a) or {}
        out.append({"id": a, "date": inf.get("date"), "current": a == s.get("asset"), "q": q, "why": hints,
                    "sensitive": suggest.sensitive((have.get(a) or {}).get("tags"))})
    best = s.get("burst_best")  # same criterion as the suggestion; the simple ranking only as a fallback
    scored = [x for x in out if x["q"] is not None]
    if best in ids:
        next(x for x in out if x["id"] == best)["best"] = True
    elif len(scored) > 1:
        max(scored, key=lambda x: x["q"])["best"] = True
    return views._why(out)


@router.post("/api/projects/{pid}/unexclude")
def api_unexclude(pid: str, asset: str = Form(...)):
    return views.reply(store.update(pid, lambda p: p["excluded"].remove(asset) if asset in p["excluded"] else None,
                        undo="allow a photo again"))


@router.get("/api/projects/{pid}/plan")
def api_plan(pid: str):
    if store.running.get(pid) in store.JOB_BLOCKS_EDITS:  # the shots are being rewritten: the stored plan until it ends
        p = store.load(pid)
        return views._plan_out(p.get("plan")) or {"shots": [], "boundaries": []}
    return views._plan_out(planning.ensure_plan(pid)["plan"])


def edit_with_plan(pid, f, undo, key=None):
    """An edit that changes the plan, answered with the new plan (made without holding up other edits) and this
    edit's edit_rev: «Undo» on its toast undoes this one, or is refused if another edit landed after it."""
    p = store.update(pid, f, undo=undo, key=key)
    return planning.plan_reply(pid, rev=p.get("edit_rev", 0))


class TransitionChange(BaseModel):
    kind: str | None = None  # None = back to automatic


@router.post("/api/projects/{pid}/transitions/{after_slot}")
def api_transition(pid: str, after_slot: int, c: TransitionChange):
    if c.kind is not None and c.kind not in plan.KINDS:
        raise HTTPException(400, tr("Invalid transition"))

    def f(p):
        if not 0 <= after_slot < len(p.get("slots") or []):
            raise HTTPException(404, tr("That shot doesn't exist"))
        o = p.setdefault("transition_overrides", {})
        if c.kind is None:
            o.pop(str(after_slot), None)
        else:
            o[str(after_slot)] = c.kind
    return edit_with_plan(pid, f, f"change the transition after shot {after_slot + 1}")


DAY = r"^\d{4}-\d{2}-\d{2}$"


class SlotOptions(BaseModel):
    people: list[str] | None = None  # None = the project's people
    together: bool = False           # only photos with all of them (by default, any of them)
    days: int | None = None          # window around the current photo; None = any date
    all: bool = False                # every photo of the filters, not only the best ones
    pair: bool = False               # for the second photo of the shot
    date_from: str | None = Field(None, pattern=DAY)  # these days (both included), instead of `days`
    date_to: str | None = Field(None, pattern=DAY)
    order: Literal["near", "new", "old"] = "near"  # with `all`: which ones are kept when there are too many


@router.post("/api/projects/{pid}/slots/{i}/options")
def api_slot_options(pid: str, i: int, o: SlotOptions):
    p = store.load(pid)
    if not 0 <= i < len(p.get("slots", [])):
        raise HTTPException(404)
    return views._why(suggest.options_for_slot(p, i, o.people, o.days, everything=o.all, pair=o.pair,
                                         together=o.together, between=(o.date_from, o.date_to),
                                         order_by=o.order))


class MoveChange(BaseModel):
    kind: str | None = None  # None = automatic


@router.post("/api/projects/{pid}/shots/{slot}")
def api_move(pid: str, slot: int, c: MoveChange):
    """The camera move / layout of the shot starting at this slot (None = automatic). Returns the new plan."""
    if c.kind is not None and c.kind not in plan.MOVES:
        raise HTTPException(400, tr("Invalid movement"))

    def f(p):
        if not 0 <= slot < len(p.get("slots") or []):
            raise HTTPException(404, tr("That shot doesn't exist"))
        o = p.setdefault("shot_overrides", {})
        if c.kind is None:
            o.pop(str(slot), None)
        else:
            o[str(slot)] = c.kind
    return edit_with_plan(pid, f, f"change the framing of shot {slot + 1}")


SNIP_MAX = 10  # seconds of a shot's preview at most
SNIPS_KEEP = 3600  # snippet previews are throwaway: removed after an hour
SNIP_WAIT = 60  # seconds one waits for the others
snip_lock = threading.Lock()  # one is made at a time: each uses every core


def prune_snippets(pid=None, keep=SNIPS_KEEP):
    """Remove the snippet previews older than `keep` seconds, of one project or of every one (at start: app.py).
    Only snippets: the videos and exports made are the user's."""
    for old in store.PROJECTS.glob(f"{pid or '*'}/snips/*.mp4"):
        try:
            if time.time() - old.stat().st_mtime > keep:
                old.unlink(missing_ok=True)
        except OSError:  # removed meanwhile
            pass


@router.post("/api/projects/{pid}/slots/{i}/snippet")
def api_snippet(pid: str, i: int):
    """~6 s of video around one shot (its look, the transitions in and out, the music), 540p, made here."""
    if not snip_lock.acquire(timeout=SNIP_WAIT):
        raise HTTPException(503, tr("Other previews are being made: try again in a moment"))
    try:
        return _make_snippet(pid, i)
    finally:
        snip_lock.release()


def _make_snippet(pid, i):
    """With `snip_lock` taken, so the project is read as it is now and not as it was before waiting."""
    p = planning.ensure_plan(pid)
    shots = (p.get("plan") or {}).get("shots") or []
    sh = next((s for s in shots if i in s["slots"]), None)
    if not sh:
        raise HTTPException(404, tr("That shot has no photo"))
    dur = p["song"]["duration"]
    a, b = max(0.0, sh["start"] - 1.5), min(dur, sh["end"] + 1.5)
    if b - a < 6:  # short shots: show a bit more around them
        pad = (6 - (b - a)) / 2
        a, b = max(0.0, a - pad), min(dur, b + pad)
    b = min(b, a + SNIP_MAX)  # a long shot (one image per part): its beginning, not half a minute of render
    d = store.PROJECTS / pid / "snips"
    d.mkdir(exist_ok=True)
    prune_snippets(pid)
    missing = [s["asset"] for s in p["slots"] if s.get("asset") and "faces" not in p.get("assets", {}).get(s["asset"], {})]
    if missing:
        p.setdefault("assets", {}).update(immich.asset_meta(missing, p.get("people")))
    name = f"snip-{i}-{uuid.uuid4().hex[:12]}.mp4"  # its own: another one of this shot may be on its way
    render.render({**p, "subs": planning.subtitle_lines(p)}, p["assets"], store.PROJECTS / pid / p["song"]["file"],
                  d / name, (960, 540), None, use_original=False, window=(a, b))
    return {"file": name, "from": round(a, 2), "to": round(b, 2)}


@router.get("/api/projects/{pid}/slots/{i}/partners")
def api_partners(pid: str, i: int):
    """Candidates for the second photo of a shot (its burst, then the rest of that day)."""
    p = store.load(pid)
    if not 0 <= i < len(p.get("slots", [])):
        raise HTTPException(404)
    return views._why(plan.partner_candidates(p, i))


class PairChange(BaseModel):
    asset: str | None = None  # None = back to the automatic choice


@router.post("/api/projects/{pid}/slots/{i}/pair")
def api_pair(pid: str, i: int, c: PairChange):
    """Choose the second photo of a shot (diptych / two prints); returns the new plan."""
    if c.asset and not immich.UUID_RE.match(c.asset):
        raise HTTPException(400)

    if c.asset:
        info = immich._info_one(c.asset)
        if not info:
            raise HTTPException(404, tr("Can't find that photo in Immich (is it another user's?)"))
        if info.get("type") == "VIDEO":
            raise HTTPException(400, tr("A video can't be the second photo"))

    def f(p):
        if not 0 <= i < len(p.get("slots", [])):
            raise HTTPException(404)
        if c.asset and c.asset in suggest.pair_taken(p, i):
            raise HTTPException(409, tr("That photo is already in another shot"))
        po = p.setdefault("pair_overrides", {})
        if c.asset:
            po[str(i)] = c.asset
            so = p.setdefault("shot_overrides", {})
            if so.get(str(i)) not in ("diptych_other", "polaroid_pair"):
                so[str(i)] = "diptych_other"  # picking a second photo means: show it
        else:
            po.pop(str(i), None)
    return edit_with_plan(pid, f, f"change the second photo of shot {i + 1}")


class MoveAmount(BaseModel):
    factor: float | None = None  # 0..1.5 x the automatic camera move; None = automatic


@router.post("/api/projects/{pid}/shots/{slot}/move")
def api_move_amount(pid: str, slot: int, c: MoveAmount):
    """How much the camera moves in a shot (still capped so the photo never pixelates). Returns the plan."""
    if c.factor is not None and not 0 <= c.factor <= 1.5:
        raise HTTPException(400)

    def f(p):
        if not 0 <= slot < len(p.get("slots") or []):
            raise HTTPException(404, tr("That shot doesn't exist"))
        m = p.setdefault("move", {})
        if c.factor is None:  # 100 % is a choice too: automatic may stop below it (pixelation limit)
            m.pop(str(slot), None)
        else:
            m[str(slot)] = round(c.factor, 2)
    return edit_with_plan(pid, f, f"change the movement of shot {slot + 1}", key=f"move:{slot}")


class CaptionChange(BaseModel):
    asset: str
    text: str | None = None  # None = back to the automatic text; "" = no text


@router.post("/api/projects/{pid}/captions")
def api_caption(pid: str, c: CaptionChange):
    """The handwritten text on the bottom edge of a print; returns the new plan."""
    if not immich.UUID_RE.match(c.asset):
        raise HTTPException(400)

    def f(p):
        caps = p.setdefault("captions", {})
        if c.text is None:
            caps.pop(c.asset, None)
        else:
            caps[c.asset] = c.text.strip()[:40]
    return edit_with_plan(pid, f, "change the photo's caption", key=f"caption:{c.asset}")


class SubToggle(BaseModel):
    on: bool


@router.post("/api/projects/{pid}/slots/{i}/subs")
def api_slot_subs(pid: str, i: int, t: SubToggle):
    """Show (or not) the subtitles of the lines this shot covers ("only the chosen ones" mode)."""
    def f(p):
        if not 0 <= i < len(p.get("slots", [])):
            raise HTTPException(404)
        for k in planning.slot_lines(p, i):
            p["lines"][k]["sub"] = t.on
    return views.reply(store.update(pid, f, undo=f"{'add' if t.on else 'remove'} the subtitle of shot {i + 1}"))


@router.post("/api/projects/{pid}/lines/{k}/sub")
def api_line_sub(pid: str, k: int, t: SubToggle):
    """Show (or not) one lyric line as a subtitle ("only the chosen ones" mode), from the lyrics view."""
    def f(p):
        if not 0 <= k < len(p.get("lines") or []):
            raise HTTPException(404)
        p["lines"][k]["sub"] = t.on
    return views.reply(store.update(pid, f, undo=f"{'add' if t.on else 'remove'} the subtitle of a line"))


class RankIds(BaseModel):
    ids: list[str]


@router.post("/api/projects/{pid}/slots/{i}/rank")
def api_slot_rank(pid: str, i: int, r: RankIds):
    """Details for sorting/filtering an explicit list of photos in the swap dialog (e.g. the suggested ones)."""
    p = store.load(pid)
    if not 0 <= i < len(p.get("slots", [])):
        raise HTTPException(404)
    return views._why(suggest.rank_for_slot(p, i, [a for a in r.ids if immich.UUID_RE.match(a)][:80]))


@router.get("/api/projects/{pid}/assets/{aid}/analysis")
def api_analysis(pid: str, aid: str, slot: int | None = None):
    if not immich.UUID_RE.match(aid):
        raise HTTPException(404)
    return insight.analyze(aid, store.load(pid), slot)


SEARCH_SHOWN = 60  # text search: the closest matches shown
SEARCH_WIDE = 200  # when sorting them by date (Immich only orders by likeness: a wider net to sort)


def _short_clips_last(items, s):
    """Search results in their order, but the clips too short for the shot last (they would freeze on their last
    frame): `rank`, which the chooser sorts a search by, follows."""
    need = float(s.get("end", 0) - s.get("start", 0)) + suggest.VIDEO_MARGIN
    short = lambda x: bool(x.get("video")) and (immich._info.get(x["id"]) or {}).get("duration", 0) < need
    out = sorted(items, key=lambda x: (short(x), x.get("rank", 0)))
    for n, x in enumerate(out):
        x["rank"] = n
    return out


@router.get("/api/projects/{pid}/search")
def api_search(pid: str, q: str, only_people: bool = True, only_dates: bool = False,
               people: list[str] | None = Query(None), slot: int | None = None, days: int | None = None,
               pair: bool = False, together: bool = False, date_from: str | None = Query(None, pattern=DAY),
               date_to: str | None = Query(None, pattern=DAY), size: int = Query(SEARCH_SHOWN, ge=1)):
    """Text search (the `size` closest matches). `date_from` / `date_to` = those days; `days` = around the photo of `slot` (-1: the project's album)
    instead of the project dates; `pair` = for the second photo of `slot` (photos only); `together` = only photos
    with all of the people. Videos come too unless the project has none (those with nobody named as well: Immich
    rarely knows who is in a video)."""
    size = min(size, SEARCH_WIDE)
    p = store.load(pid)
    on_slot = slot is not None and 0 <= slot < len(p.get("slots", []))
    exclude = set(p.get("excluded", []))
    if pair and on_slot:
        exclude |= suggest.pair_taken(p, slot)
    d_from, d_to = (p.get("date_from"), p.get("date_to")) if only_dates else (None, None)
    album = None
    if days is not None and on_slot:
        d_from, d_to = suggest.date_window(p, slot, days)
        if days == -1:
            album = set(immich.album_assets(p.get("album_id")))
    if date_from or date_to:
        d_from, d_to = date_from, date_to
    # ask for more than shown, since some are dropped afterwards
    ids = immich.search(q, (people or p.get("people")) if only_people else None, d_from, d_to,
                        limit=1000 if album is not None else min(1000, size + len(exclude)), exclude=exclude,
                        videos=album is None and not pair and (p.get("videos") or "some") != "off", together=together)
    ids = [x for x in ids if album is None or x in album][:size]
    if on_slot:
        # with fit, quality, dates... for sorting and filtering; faces of the closest matches only (the rest are
        # there to be sorted by date, and each face lookup is an Immich call)
        out = views._why(suggest.rank_for_slot(p, slot, ids, faces=SEARCH_SHOWN))
        return _short_clips_last(out, p["slots"][slot])
    return [{"id": a, "date": immich._info.get(a, {}).get("date")} for a in ids]
