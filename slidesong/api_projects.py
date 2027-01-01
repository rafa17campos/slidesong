"""API: projects themselves: list, create, settings, song, jobs, versions, locking, undo, deleting."""
import json
import secrets
import shutil
import threading
from pathlib import Path

from fastapi import File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import analyze, clock, history, schema, i18n, insights, lexicon, immich, learn, own, plan, remote, render, scores, suggest
from .i18n import localize, tr
from fastapi import APIRouter
from . import api_learning, api_system, jobs, planning, store, views

router = APIRouter()
MAX_SONG = 512 * 2 ** 20  # bytes: more than an hour of WAV


@router.post("/api/projects/{pid}/cancel")
def api_cancel(pid: str):
    """Stop the project's running job (here and on the GPU worker); nothing half-done is kept."""
    ev = store.cancels.get(pid)
    if ev:
        ev.set()
    return {"ok": True, "running": store.running.get(pid)}


@router.get("/api/projects")
def api_projects():
    out = []
    for d, p in store.read_all():
        cover = next((s["asset"] for s in p.get("slots", []) if s.get("asset")), None)
        running = store.running.get(p["id"])
        job = (p.get("jobs") or {}).get(running) or {} if running else {}
        out.append({"id": p["id"], "title": p["title"], "updated": clock.aware(p.get("updated")), "cover": cover,
                    "slots": len(p.get("slots", [])), "source": p.get("source") or "immich", "renders": len(p.get("renders", [])),
                    # what the home page needs to say where each project is
                    "song": bool(p.get("song")), "photos": sum(1 for s in p.get("slots", []) if s.get("asset")),
                    "finals": sum(1 for r in p.get("renders", []) if str(r.get("quality", "")).startswith("final")),
                    "running": running, "progress": job.get("progress"),
                    "frozen": bool(p.get("frozen")), "parent": (p.get("parent") or {}).get("id")})
    return sorted(out, key=lambda x: x["updated"] or "", reverse=True)


@router.post("/api/projects")
def api_create(title: str = Form(..., min_length=1, max_length=120), source: str = Form("immich")):
    """A new project. `source` is its kind, for good: Immich photos, or images of its own (own.py)."""
    if source not in ("immich", "own"):
        raise HTTPException(400, tr("Invalid option"))
    pid = f"{store.slugify(title)}-{secrets.token_hex(2)}"
    d = store.PROJECTS / pid
    d.mkdir(parents=True)
    p = {"id": pid, "title": title, "title_overlay": "", "people": [], "date_from": None, "date_to": None,
         "theme": "", "pace": "normal", "lyrics": "", "song": None, "lines": [], "slots": [], "assets": {},
         "excluded": [], "renders": [], "jobs": {}, "created": clock.now(),
         "language": i18n.lang()}
    if source == "own":  # a few images over the parts of the song, with the lyrics on screen
        p.update(source="own", images=[], pace="parts", subtitles="all")
    else:
        p["source"] = "immich"
    store.save(schema.new(p))
    return {"id": pid}


@router.get("/api/projects/{pid}/coverage")
def api_coverage(pid: str):
    """How many of the project's candidate photos are not analysed on the GPU yet (quality scores and RAM++ tags,
    which the sensitive-photo warnings come from), and whether the GPU worker is there to do it (`worker`: it answers;
    `busy`: with another job, which a suggestion waits for; `can_analyse`: it has what it takes)."""
    p = store.load(pid)
    ids = jobs.pool_ids(p)
    if insights.configured():
        insights.pull(ids)  # what the other app already has (insights.py); it queues what it lacks
    pending = set(scores.missing(ids)) | set(scores.untagged(ids))
    w = remote.health() or {}
    other = insights.status()
    if other is not None and not w:  # the other app drives its own worker: it can analyse when that one is on
        return {"pool": len(ids), "pending": len(pending), "worker": bool(other.get("workerOnline")), "busy": False,
                "name": localize(remote.NAME), "can_analyse": bool(other.get("workerOnline")), "configured": True}
    return {"pool": len(ids), "pending": len(pending), "worker": bool(w), "busy": bool(w.get("busy")), "name": localize(remote.NAME),
            "can_analyse": bool(w.get("scorer") and w.get("tagger")), "configured": api_system.analysis_configured()}


class Freeze(BaseModel):
    on: bool


@router.post("/api/projects/{pid}/freeze")
def api_freeze(pid: str, f: Freeze):
    """Block a finished project (kept as it is; videos can still be made) or unblock it."""
    if pid in store.running:
        raise HTTPException(409, tr("Wait until the running job finishes"))

    if f.on and any(s.get("asset") for s in store.load(pid).get("slots") or []):
        with store.lock(pid):
            planning.ensure_plan(pid)  # the plan it is blocked with is the one it will keep

    def g(p):
        if f.on:
            p["frozen"] = {"at": clock.now()}
        else:
            p.pop("frozen", None)
    store.update(pid, g)
    return api_get(pid)


class Duplicate(BaseModel):
    title: str


# what a new version does not take from the original: its files, jobs and history
NOT_COPIED = ("renders", "exports", "jobs", "frozen", "edit_rev", "updated", "prep", "running", "cancelling",
              "server_now", "history")


@router.post("/api/projects/{pid}/duplicate")
def api_duplicate(pid: str, dup: Duplicate):
    """A new version: the whole project (song, analysis, lyrics, photos, pins, framing, texts, settings) under a
    new id, without its videos, exports or undo history. It remembers which project it comes from."""
    title = dup.title.strip()[:120]
    if not title:
        raise HTTPException(400, tr("Give it a name"))
    src = store.pdir(pid)
    with store.lock(pid):
        p = store.load(pid)
    new = f"{store.slugify(title)}-{secrets.token_hex(2)}"
    d = store.PROJECTS / new
    d.mkdir(parents=True)
    try:
        if (p.get("song") or {}).get("file") and (src / p["song"]["file"]).exists():
            shutil.copy2(src / p["song"]["file"], d / p["song"]["file"])  # a copy: a new MP3 overwrites it in place
        if (src / "images").is_dir():
            shutil.copytree(src / "images", d / "images")
        q = {k: v for k, v in p.items() if k not in NOT_COPIED}
        # lineage: the first project of the family; versions share what they teach the suggestion (learn.py)
        q.update(id=new, title=title, renders=[], exports=[], jobs={}, parent={"id": pid, "title": p.get("title")},
                 lineage=p.get("lineage") or pid,
                 created=clock.now())
        store.save(q)
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    return {"id": new}


@router.get("/api/projects/{pid}")
def api_get(pid: str):
    p = store.load(pid)
    p["running"] = store.running.get(pid)
    p["cancelling"] = bool(store.cancels.get(pid) and store.cancels[pid].is_set())
    p["server_now"] = clock.now()  # for elapsed time / ETA in the page
    p["history"] = history.summary(store.PROJECTS / pid)  # labels of the next undo / redo
    p["video_hash"] = planning.video_hash_now(p)
    p["lyrics_detected"] = lexicon.detect(p.get("lyrics") or "")  # for «Automatic (Spanish)»
    st = jobs.prep.get(pid)
    if st:
        p["prep"] = {k: st.get(k) for k in ("state", "total", "done", "error")}
    return views.reply(p)


def _history_step(pid, direction, expect_rev=None):
    d = store.pdir(pid)
    with store.lock(pid):  # a job starts under it too (jobs.run_job)
        # like edits: only analyse and suggest (which write the shots back) block it; a render or export does not
        running = store.running.get(pid)
        if running in store.JOB_BLOCKS_EDITS:
            raise HTTPException(409, tr("Wait until «{job}» finishes", job=i18n.JOB_NAME[running]))
        p = store.editable(store.load(pid))
        # «Undo» on a toast undoes that action only: refuse if another edit came after it
        if expect_rev is not None and p.get("edit_rev", 0) != expect_rev:
            raise HTTPException(409, tr("You've made another change since: undo in order with ↶"))
        old_pool = [p.get(k) for k in jobs.POOL_KEYS]

        def save(q):
            q["edit_rev"] = q.get("edit_rev", 0) + 1
            store.save(q)
        entry = history.step(d, p, direction, save)  # the project first: a failed save keeps the step
        if entry is None:
            raise HTTPException(409, tr("Nothing to undo") if direction == "undo" else tr("Nothing to redo"))
        try:  # what the undone edit taught the suggestion is forgotten too, until it is redone
            if direction == "undo" and entry.get("feedback") is not None:
                gone = []
                learn.forget(pid, entry["feedback"], gone)
                history.note_forgotten(d, gone)
            elif direction == "redo" and entry.get("forgotten") and p.get("teaches") is not False:
                learn.bring_back(pid, entry["forgotten"])
        except Exception as e:
            print("feedback of an undone edit:", e)
    if p.get("slots") and any(s.get("asset") for s in p["slots"]):
        planning.ensure_plan(pid)  # not under the lock: it may wait for Immich
    if [p.get(k) for k in jobs.POOL_KEYS] != old_pool and remote.available():
        threading.Timer(1.0, jobs.start_prepare, args=(pid,)).start()
    return {**api_get(pid), "undone" if direction == "undo" else "redone": localize(entry["label"])}


@router.post("/api/projects/{pid}/undo")
def api_undo(pid: str, expect_rev: int | None = None):
    return _history_step(pid, "undo", expect_rev)


@router.post("/api/projects/{pid}/redo")
def api_redo(pid: str):
    return _history_step(pid, "redo")


@router.delete("/api/projects/{pid}")
def api_delete(pid: str):
    d = store.pdir(pid)
    with store.lock(pid), store.glock:  # no edit, and no job, starts in between
        try:
            raw = (d / "project.json").read_text()
        except FileNotFoundError:  # a double tap: the first one took it
            raise HTTPException(404, tr("Project not found"))
        store.editable(json.loads(raw))  # not load(): one of a newer Slidesong can go too
        if pid in store.running:
            raise HTTPException(409, tr("A job is running"))
        (d / "project.json").unlink()  # gone from here on; the files go after, without holding everyone up
    shutil.rmtree(d, ignore_errors=True)
    return {"ok": True}


DATE = r"^(\d{4}-\d{2}-\d{2})?$"  # yyyy-mm-dd, or empty to clear


class Settings(BaseModel):
    title: str | None = Field(None, max_length=120)
    title_overlay: str | None = Field(None, max_length=120)
    people: list[str] | None = Field(None, max_length=60)
    date_from: str | None = Field(None, pattern=DATE)
    date_to: str | None = Field(None, pattern=DATE)
    theme: str | None = Field(None, max_length=200)
    pace: str | None = None
    lyrics: str | None = Field(None, max_length=20000)
    album_id: str | None = None
    order: str | None = None  # strict | flex | free
    videos: str | None = None  # off | some | many
    flex_days: int | None = None  # "flexible" order: how many days a photo may move
    learned: bool | None = None  # use the weights learned from corrections (False = defaults only)
    shirtless: str | None = None  # show (just flag) | avoid | never (never proposed; can still be chosen by hand)
    subtitles: str | None = None  # off | all | some (only the lines marked with 💬)
    motion: str | None = None  # calm | normal | lively (camera moves)
    lyrics_lang: str | None = None  # the song's language: "auto" (detected from the lyrics) or "es", "en"…
    avoid: str | None = Field(None, max_length=200)  # «Avoid»: what the photos of this project should not look like
    tuning: dict[str, int] | None = None  # this project's levels per signal (on top of the general ones)


SETTING_NAMES = {"title": "the title", "title_overlay": "the opening text", "people": "the people",
                 "date_from": "the dates", "date_to": "the dates", "theme": "the theme", "pace": "the pace",
                 "lyrics": "the lyrics", "album_id": "the album", "order": "the order", "videos": "the videos",
                 "flex_days": "the date margin", "learned": "the learning", "shirtless": "the sensitive photos",
                 "subtitles": "the subtitles", "motion": "the movement", "avoid": "what to avoid",
                 "tuning": "this project's settings", "lyrics_lang": "the song's language"}
NULLABLE = ("date_from", "date_to", "album_id", "flex_days")  # null clears these; the rest cannot be empty


@router.patch("/api/projects/{pid}")
def api_settings(pid: str, s: Settings):
    data = s.model_dump(exclude_unset=True)
    if any(v is None and k not in NULLABLE for k, v in data.items()):
        raise HTTPException(400, tr("Invalid setting"))
    if data.get("album_id") and not immich.UUID_RE.match(data["album_id"]):
        raise HTTPException(400, tr("Invalid album"))
    for k in ("date_from", "date_to", "album_id"):
        if k in data and data[k] == "":
            data[k] = None
    if "flex_days" in data and data["flex_days"] is not None and not 1 <= data["flex_days"] <= 365:
        raise HTTPException(400, tr("Invalid margin"))
    if "videos" in data and data["videos"] not in ("off", "some", "many"):
        raise HTTPException(400, tr("Invalid video option"))
    if "motion" in data and data["motion"] not in plan.MOTION:
        raise HTTPException(400, tr("Invalid movement style"))
    if "subtitles" in data and data["subtitles"] not in ("off", "all", "some"):
        raise HTTPException(400, tr("Invalid subtitles option"))
    if "shirtless" in data and data["shirtless"] not in suggest.SHIRTLESS_PENALTY:
        raise HTTPException(400, tr("Invalid option"))
    if "order" in data and data["order"] not in ("strict", "flex", "free"):
        raise HTTPException(400, tr("Invalid order"))
    if "pace" in data and data["pace"] not in analyze.PACES:
        raise HTTPException(400, tr("Invalid pace"))
    if "lyrics_lang" in data and data["lyrics_lang"] not in ("auto", *lexicon.LANGUAGES):
        raise HTTPException(400, tr("Invalid language"))
    if data.get("tuning") is not None:
        api_learning._check_levels(data["tuning"])
        data["tuning"] = {k: v for k, v in data["tuning"].items() if v}  # «Normal» is the absence of a level

    before = store.editable(store.load(pid))
    if any(k in data and data[k] != before.get(k) for k in jobs.POOL_KEYS) and remote.available():
        threading.Timer(2.0, jobs.start_prepare, args=(pid,)).start()  # after this update is saved

    def f(p):
        old_pace = p.get("pace")
        p.update(data)
        # changing the pace rebuilds the shots (if the song was analyzed)
        if p.get("pace") != old_pace and (p.get("song") or {}).get("beats"):
            new = analyze.plan_slots(p["song"]["duration"], p["song"]["beats"], p["lines"], p["pace"])
            planning.reslot(p, p["slots"], new)  # keep the photos (and pins) already chosen, with their choices
        elif p.get("source") == "own" and p.get("pace") != old_pace:
            own.spread(p)
    names = list(dict.fromkeys(SETTING_NAMES.get(k, k) for k in data))
    what = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)
    return views.reply(store.update(pid, f, undo=f"change {what}" if names else None, key="settings:" + ",".join(sorted(data))))


def _no_job(pid):
    store.editable(store.load(pid))
    if pid in store.running:
        raise HTTPException(409, tr("Wait until the running job finishes"))


@router.post("/api/projects/{pid}/song")
def api_song(pid: str, file: UploadFile = File(...)):
    """A new MP3. Checked before it replaces the old one; the shots are rebuilt by the next analysis, which
    carries the chosen photos (and pins) over to the new shots at the same moments."""
    d = store.pdir(pid)
    _no_job(pid)  # before reading it all; checked again when it replaces the old one
    ext = Path(file.filename or "song.mp3").suffix.lower()
    if ext not in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
        raise HTTPException(400, tr("Audio format not supported"))
    tmp = d / f"upload-{secrets.token_hex(6)}{ext}.part"  # its own: two uploads at once do not mix
    try:
        try:
            with open(tmp, "wb") as fh:
                while chunk := file.file.read(1 << 20):
                    if fh.tell() + len(chunk) > MAX_SONG:
                        raise HTTPException(413, tr("The song is too big (512 MB at most)"))
                    fh.write(chunk)
            dur = analyze.duration(tmp)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(400, tr("That file doesn't look like a song that can be read"))
        name = "song" + ext

        def f(p):
            planning.set_lines(p, [])  # first: the videos made are compared with the song as it was
            if any(s.get("asset") for s in p.get("slots") or []):
                p["slots_kept"] = p["slots"]  # the next analysis carries these photos over
            p["song"] = {"file": name, "name": file.filename, "duration": dur,
                         "uploaded": clock.now()}
            p["slots"] = []
        with store.lock(pid):  # a job starts under it too (jobs.run_job)
            _no_job(pid)
            for old in d.glob("song.*"):
                if old.name != name:
                    old.unlink(missing_ok=True)
            tmp.replace(d / name)
            history.clear(d)
            return views.reply(store.update(pid, f))
    finally:
        tmp.unlink(missing_ok=True)


@router.post("/api/projects/{pid}/analyze")
def api_analyze(pid: str):
    p = store.editable(store.load(pid))
    if not p.get("song"):
        raise HTTPException(400, tr("Upload the song first"))
    jobs.run_job(pid, "analyze", jobs.job_analyze(pid))
    return {"ok": True}


@router.post("/api/projects/{pid}/suggest")
def api_suggest(pid: str):
    p = store.editable(store.load(pid))
    if not p.get("slots"):
        raise HTTPException(400, tr("Analyze the song first"))
    if p.get("source") == "own" and not p.get("images"):
        raise HTTPException(400, tr("Add an image first"))
    jobs.run_job(pid, "suggest", jobs.job_suggest(pid))
    return {"ok": True}


@router.post("/api/projects/{pid}/render")
def api_render(pid: str, quality: str = "preview"):
    p = store.load(pid)
    if quality not in render.SIZES:
        raise HTTPException(400)
    if not any(s.get("asset") for s in p.get("slots", [])):
        raise HTTPException(400, tr("No photos chosen"))
    jobs.run_job(pid, "render", jobs.job_render(pid, quality))
    return {"ok": True}


@router.post("/api/projects/{pid}/export")
def api_export(pid: str):
    p = store.load(pid)
    if not any(s.get("asset") for s in p.get("slots", [])):
        raise HTTPException(400, tr("No photos chosen"))
    jobs.run_job(pid, "export", jobs.job_export(pid))
    return {"ok": True}
