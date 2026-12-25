"""Projects on disk: where they live, reading and writing them one edit at a time, and which job each one runs."""
import json
import os
import re
import threading
import unicodedata
from pathlib import Path

from fastapi import HTTPException

from . import clock, history, schema, i18n, learn
from . import config
from .i18n import tr


DATA = config.DATA
PROJECTS = DATA / "projects"


def make_data_folder(projects: Path):
    """The data folder, or a plain word on why it cannot be used (a bind mount Docker made is root's)."""
    why = ""
    try:
        projects.mkdir(parents=True, exist_ok=True)
        writable = os.access(projects, os.W_OK)
    except OSError as e:  # not allowed, a read-only mount, a file in the way…
        writable, why = False, f" ({e.strerror})"
    if not writable:
        user = f"{os.getuid()}:{os.getgid()}" if hasattr(os, "getuid") else "this user"
        raise SystemExit(f"Slidesong cannot write in its data folder ({projects.parent}) as user {user}{why}. With Docker "
                         "it is ./data on your machine, or what SLIDESONG_DATA in .env says: create that folder before "
                         f"starting (mkdir -p) and give it to that user (sudo chown -R {user} <folder>), or set PUID "
                         "and PGID in .env to its owner.")


make_data_folder(PROJECTS)
_locks: dict[str, threading.RLock] = {}
glock = threading.Lock()


def lock(pid):
    with glock:
        return _locks.setdefault(pid, threading.RLock())


PID = re.compile(r"[a-z0-9-]{3,80}")  # what a project id looks like (slugify + a few hex digits)


def pdir(pid) -> Path:
    if not PID.fullmatch(pid or ""):
        raise HTTPException(404)
    d = PROJECTS / pid
    if not (d / "project.json").exists():
        raise HTTPException(404, tr("Project not found"))
    return d


SONG = re.compile(r"song\.\w+")  # a project's song, always in its own folder


def load(pid) -> dict:
    """A project, brought up to date in memory (its next save stores it so; schema.py). It may come from a backup
    somebody else made: what in it says where to read or write is checked, not believed."""
    p = json.loads((pdir(pid) / "project.json").read_text())
    p["id"] = pid
    song = (p.get("song") or {}).get("file")
    if song and not SONG.fullmatch(str(song)):
        raise HTTPException(409, tr("This project's song is not a file of its own"))
    try:
        schema.upgrade(p)
    except schema.TooNew:
        raise HTTPException(409, tr("This project was saved by a newer Slidesong: update Slidesong to open it"))
    return p


def save(p: dict, touch=True):
    """Atomic write. `touch` = this is a change of the project (it moves up in the list); derived data
    (the plan, cached photo sizes) is saved without touching."""
    d = PROJECTS / p["id"]
    if touch:
        p["updated"] = clock.now()
    tmp = d / "project.json.tmp"
    tmp.write_text(json.dumps(p, ensure_ascii=False, indent=1, default=str))
    tmp.replace(d / "project.json")


FROZEN = "The project is locked: unlock it (⋯ menu) or create a new version to change it"


def editable(p):
    """User edits are refused on a blocked ("frozen") project: it is kept as it is. Videos can still be made."""
    if p.get("frozen"):
        raise HTTPException(423, tr(FROZEN))
    return p


JOB_BLOCKS_EDITS = {"analyze", "suggest"}  # jobs that write the shots back when they end


def update(pid, fn, undo=None, key=None, job=False, touch=True):
    """Load, change with fn, save. With `undo` (a label for the page), the edit can be undone (history.py);
    `key` names the control so a run of edits on it (a slider, typing) is one undo step. Every user edit has
    an undo label, so that is also where a blocked project refuses them."""
    with lock(pid):
        p = load(pid)
        if undo:
            editable(p)
            # analyze and suggest write the shots back when they end: an edit made meanwhile would be lost
            now = running.get(pid)
            if not job and now in JOB_BLOCKS_EDITS:
                raise HTTPException(409, tr("Wait until «{job}» finishes to change anything", job=i18n.JOB_NAME[now]))
        before = history.snapshot(p) if undo else None
        fn(p)
        if undo and history.snapshot(p) != before:
            history.push(PROJECTS / pid, undo, before, key, learn.now())  # what this edit teaches is logged after
            p["edit_rev"] = p.get("edit_rev", 0) + 1  # renders remember it: "this video is N changes old"
        save(p, touch)
        return p


def slugify(s):
    s = unicodedata.normalize("NFD", s.lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:40] or "video"


running: dict[str, str] = {}
cancels: dict[str, threading.Event] = {}


def read_all():
    """(dir, project) for every readable project; a damaged project.json is reported and skipped."""
    for d in sorted(PROJECTS.iterdir()):
        f = d / "project.json"
        if f.exists():
            try:
                yield d, {**json.loads(f.read_text()), "id": d.name}
            except (OSError, ValueError, TypeError) as e:
                print(f"project {d.name} unreadable:", e)


def all_projects():
    return [p for _, p in read_all()]
