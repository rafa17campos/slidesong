"""API: what is not one project's: people and albums, settings for the page, the worker, Immich, backups."""
import json
import os
import secrets
import threading
from collections import Counter
from datetime import datetime

from fastapi import HTTPException
from fastapi.responses import FileResponse

from . import backup, clock, insights, lexicon, immich, learn, remote, scores
from . import config
from .i18n import localize, tr
from fastapi import APIRouter
from . import store

router = APIRouter()


@router.get("/api/people")
def api_people():
    """Immich's named people, with `used` = in how many of the projects they were chosen ("las que más salen")."""
    used = Counter(n for p in store.all_projects() for n in p.get("people") or [])
    return [{**x, "used": used.get(x["name"], 0)} for x in immich.people()]


@router.get("/api/config")
def api_config():
    return {"immich_web": os.environ.get("IMMICH_WEB_URL", ""),
            # the source code of what is running (AGPL-3.0 §13): a modified copy must point to its own source
            "source_url": config.env("SOURCE_URL", "https://github.com/rafa17campos/slidesong"),
            # «Copy reference for Claude» (project menu, photo details): text to paste into a chat with an
            # assistant that can read this app's data; off unless SLIDESONG_ASSISTANT_REFERENCES=1
            "assistant_refs": (config.env("ASSISTANT_REFERENCES", "") or "").lower() in ("1", "true", "yes"),
            "song_languages": list(lexicon.LANGUAGES)}  # the languages songs can be read in (slidesong/languages/)


@router.get("/api/albums")
def api_albums():
    return immich.albums()


BACKUP_TMP = store.DATA / "cache" / "backup"
BACKUP_LAST = store.DATA / "backup.json"  # when the last whole backup was made (shown on the home page)


def _backup_projects(project: str | None):
    if project:
        return [(project, store.pdir(project))]
    return [(d.name, d) for d, _ in store.read_all()]


@router.get("/api/backup/info")
def api_backup_info():
    """What a whole backup takes, to choose whether the videos go in."""
    base = videos = 0
    n = 0
    for d, p in store.read_all():
        n += 1
        base += sum(f.stat().st_size for f in backup.project_files(d, p, False))
        videos += backup.videos_size(d, p)
    base += sum((store.DATA / f).stat().st_size for f in (*backup.WHOLE_FILES, "scores.sqlite") if (store.DATA / f).exists())
    last = None
    if BACKUP_LAST.exists():
        try:
            last = json.loads(BACKUP_LAST.read_text())
            last["made"] = clock.aware(last.get("made"))
        except ValueError:
            pass
    return {"projects": n, "size": base, "videos_size": videos, "last": last}


backup_lock = threading.Lock()  # one backup made at a time (its download goes on without it)


class _Sent(FileResponse):
    """A file sent once, then `done()`: also when the download is stopped half-way (no background task runs then)."""
    def __init__(self, *a, done, **k):
        super().__init__(*a, **k)
        self.done = done

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.done()


@router.post("/api/backup")
def api_backup(videos: bool = False, project: str | None = None):
    """Download a backup zip: everything, or one project (?project=). Built in a temporary file (a few seconds;
    longer with the videos) and removed once sent. A POST: another site's page cannot have it made without
    saying where it comes from (guard.py), as an <img> could with a GET."""
    projects = _backup_projects(project)
    if not backup_lock.acquire(blocking=False):
        raise HTTPException(409, tr("A backup is being made: wait until it is ready"))
    tmp = BACKUP_TMP / f"{secrets.token_hex(6)}.zip"  # its own name: the next backup can start while it is sent
    try:
        BACKUP_TMP.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M")
        name = f"slidesong-{project}-{stamp}.zip" if project else f"slidesong-backup-{stamp}.zip"
        m = backup.build(tmp, data=store.DATA, projects=projects, videos=videos, whole=not project,
                         project_lock=store.lock, learn_lock=learn._lock, scores_lock=scores._lock, scores_db=scores.DB)
        if not project:
            BACKUP_LAST.write_text(json.dumps({"made": m["made"], "videos": videos, "projects": len(m["projects"]),
                                               "size": tmp.stat().st_size}))
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    finally:
        backup_lock.release()
    return _Sent(tmp, media_type="application/zip", filename=name, headers={"Cache-Control": "no-store"},
                 done=lambda: tmp.unlink(missing_ok=True))


@router.get("/api/worker")
def api_worker():
    h = remote.health()
    return {"name": localize(remote.NAME), "online": bool(h), "busy": bool(h and h.get("busy")), "info": h,
            # whether there is one at all (it is optional), and whether anything gives the photo scores and tags
            "configured": remote.configured(), "analysis": analysis_configured()}


def analysis_configured():
    return remote.configured() or insights.configured()


@router.get("/api/immich")
def api_immich():
    """Why Immich cannot be used right now, for the page to say so (None: it can)."""
    return {"problem": immich.problem()}
