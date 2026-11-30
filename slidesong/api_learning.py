"""API: the «Learning» page (what was learned, the levels set by hand, the corrections)."""
import re
from collections import Counter

from fastapi import HTTPException
from pydantic import BaseModel

from . import clock, learn, suggest
from .i18n import tr
from fastapi import APIRouter
from . import jobs, store

router = APIRouter()


@router.get("/api/learning")
def api_learning():
    return {**_learning_status(), "running": jobs.learning_lock.locked()}


def _learning_status():
    st = learn.status()
    return {**st, "updated": clock.aware(st["updated"])} if st.get("updated") else st


def _check_levels(levels: dict):
    for k, v in levels.items():
        if k not in suggest.DEFAULT_WEIGHTS or v not in suggest.LEVELS:
            raise HTTPException(400, tr("Invalid setting"))


@router.get("/api/learning/detail")
def api_learning_detail():
    """Everything the «Learning» page shows: each signal with its hand-tuned default, what learning would
    make of it, the level set by hand; and the projects with how many corrections each has given."""
    st = _learning_status()
    learned = st.get("weights") or {}
    levels = suggest.tuning()["levels"]
    evs = learn.events()
    count = Counter(e.get("project") for e in evs if e["action"] in ("set", "reject"))
    accepted = Counter(e.get("project") for e in evs if e["action"] == "accept")
    projects = [{"id": p["id"], "title": p.get("title"), "teaches": p.get("teaches") is not False,
                 "learned": p.get("learned") is not False, "tuning": p.get("tuning") or {},
                 "corrections": count.pop(p["id"], 0), "accepted": accepted.pop(p["id"], 0)}
                for _, p in store.read_all()]
    # corrections of deleted projects still teach
    projects += [{"id": pid, "title": None, "teaches": True, "learned": True, "tuning": {}, "corrections": n,
                  "accepted": accepted.pop(pid, 0), "deleted": True} for pid, n in count.items()]
    return {"status": {**st, "running": jobs.learning_lock.locked()},
            "signals": [{"key": k, "default": suggest.DEFAULT_WEIGHTS[k], "learned": learned.get(k),
                         "level": levels.get(k, 0)} for k in suggest.FEATURES],
            "levels": suggest.LEVELS, "projects": projects}


class Levels(BaseModel):
    levels: dict[str, int]


@router.put("/api/learning/levels")
def api_learning_levels(body: Levels):
    """The levels set by hand for every project (a signal left out is «Normal»)."""
    _check_levels(body.levels)
    with jobs.learning_prefs_lock:
        t = suggest.tuning()
        t["levels"] = {k: v for k, v in body.levels.items() if v}
        suggest.save_tuning(t)
    return api_learning_detail()


@router.get("/api/learning/events")
def api_learning_events(project: str | None = None, accepted: bool = False, offset: int = 0, limit: int = 30):
    """The corrections, newest first (with the shots left alone at a final render if `accepted`)."""
    titles = {p["id"]: p.get("title") for _, p in store.read_all()}
    evs = [e for e in learn.events() if (accepted or e["action"] != "accept")
           and (not project or e.get("project") == project)]
    evs.reverse()
    page = evs[max(0, offset):max(0, offset) + max(1, min(limit, 100))]
    return {"total": len(evs), "events": [
        {"ts": e.get("ts"), "when": clock.aware(e.get("ts")), "project": e.get("project"), "title": titles.get(e.get("project")),
         "slot": e.get("slot"), "action": e["action"], "source": e.get("source"), "new": e.get("new"),
         "old": e.get("old"), "lyric": (e.get("cue") or {}).get("lyric")} for e in page]}


@router.delete("/api/learning/events")
def api_learning_remove(ts: str, project: str):
    """Take one correction out of the learning (a mistake, a test); the weights are fitted again."""
    with jobs.learning_prefs_lock:
        gone = learn.remove(ts, project)
    if not gone:
        raise HTTPException(404, tr("That correction is no longer there"))
    jobs.relearn_later(force=True)
    return {"ok": True}


class Teach(BaseModel):
    on: bool


@router.post("/api/learning/projects/{pid}")
def api_learning_project(pid: str, body: Teach):
    """Whether a project teaches the app. Turning it off also forgets what it taught (a deleted project's
    corrections can only be forgotten)."""
    if not re.fullmatch(r"[a-z0-9-]{3,80}", pid):
        raise HTTPException(404)
    if (store.PROJECTS / pid / "project.json").exists():
        store.update(pid, lambda p: p.update(teaches=body.on), touch=False)
    elif body.on:
        raise HTTPException(404, tr("Project not found"))
    forgotten = 0 if body.on else learn.reset(store.all_projects(), only=pid)
    jobs.relearn_later(force=True)
    return {"ok": True, "forgotten": forgotten}


class Reset(BaseModel):
    project: str | None = None


@router.post("/api/learning/reset")
def api_learning_reset(body: Reset):
    """«Start over»: forget what everything (or one project) taught. The levels set by hand stay."""
    if body.project is not None and not re.fullmatch(r"[a-z0-9-]{3,80}", body.project):
        raise HTTPException(404)
    if jobs.learning_lock.locked():
        raise HTTPException(409, tr("It is learning right now: wait until it finishes"))
    with jobs.learning_prefs_lock:
        forgotten = learn.reset(store.all_projects(), only=body.project)
    jobs.relearn_later(force=True)
    return {"ok": True, "forgotten": forgotten}


@router.post("/api/learning/relearn")
def api_relearn():
    jobs.relearn_later(force=True)
    return {"running": True}
