"""Slidesong: web app that turns Immich photos plus a song into a video. This module puts it together: the
request path (compression, language, protections, host names), what runs at start, and the API modules."""
import asyncio
import json
import shutil
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.middleware.gzip import DEFAULT_EXCLUDED_CONTENT_TYPES, GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import guard, schema, insight, own, remote
from . import config
from . import api_images, api_learning, api_media, api_projects, api_shots, api_system, store, web


@asynccontextmanager
async def lifespan(_app):
    remote.warn_if_half_configured()
    try:
        await asyncio.to_thread(cleanup_after_restart)
    except Exception as e:
        print("cleanup failed:", e)
    try:
        await asyncio.to_thread(insight.warm_up)
    except Exception as e:  # the ML service may be down; the panel will retry on demand
        print("warm-up failed:", e)
    yield


def cleanup_after_restart():
    """Jobs live in this process only: after a restart, the ones still marked running were interrupted.
    Mark them so, and remove what they left half-written; keep the preview-clip cache to a month and the snippet
    previews to an hour. Older projects
    are stored up to date (schema.py). A project folder left without project.json (a deletion or a new version
    cut short) goes."""
    for d in store.PROJECTS.iterdir() if store.PROJECTS.exists() else ():
        f = d / "project.json"
        if not f.exists():
            if abandoned(d):
                print(f"removing {d.name}: a project folder without project.json")
                shutil.rmtree(d, ignore_errors=True)
            continue
        try:
            p = {**json.loads(f.read_text()), "id": d.name}
        except (OSError, ValueError, TypeError):
            continue
        try:
            changed = schema.upgrade(p)  # older projects, a restored backup: stored up to date
        except schema.TooNew:
            print(f"project {d.name} was saved by a newer Slidesong: left as it is")
            changed = None  # not to be written by this version
        stale = [k for k, j in (p.get("jobs") or {}).items() if j.get("state") == "running"]
        for k in stale:
            p["jobs"][k].update(state="error", error="Interrupted when Slidesong restarted")
        if changed is not None and (stale or changed):
            store.save(p, touch=False)
        for part in [*d.glob("renders/*.part.mp4"), *d.glob("renders/*.dl"), *d.glob("exports/tmp*"),
                     *d.glob("upload*.part")]:
            shutil.rmtree(part, ignore_errors=True) if part.is_dir() else part.unlink(missing_ok=True)
    shutil.rmtree(api_system.BACKUP_TMP, ignore_errors=True)  # a backup being downloaded when it stopped
    api_shots.prune_snippets()  # of projects no snippet is made of any more too
    clips = store.DATA / "cache" / "clips"
    if clips.exists():
        month = time.time() - 30 * 86400
        for c in clips.iterdir():
            if c.suffix in (".src", ".tmp") or c.name.endswith(".tmp.mp4") or c.stat().st_mtime < month:
                c.unlink(missing_ok=True)


def abandoned(d):
    """A folder of PROJECTS that is no project: no project.json, nor one being written. Only real folders named like
    a project (not a link, not lost+found)."""
    return (not d.is_symlink() and d.is_dir() and bool(store.PID.fullmatch(d.name))
            and not any(x.exists() or x.is_symlink() for x in (d / "project.json", d / "project.json.tmp")))


app = FastAPI(title="Slidesong", lifespan=lifespan)
# The project JSON is ~0.5 MB and polled during jobs: compress text, never media (already compressed, ranged).
app.add_middleware(GZipMiddleware, minimum_size=1024, exclude_content_types=DEFAULT_EXCLUDED_CONTENT_TYPES + (
    "video/mp4", "video/quicktime", "audio/mpeg", "audio/wav", "audio/mp4", "audio/ogg", "audio/flac",
    "image/jpeg", "image/webp", "image/png", "image/avif", "image/heic", "image/heif", "application/zip",
    "font/woff2", "application/octet-stream"))
app.add_middleware(guard.BodyLimit, files=api_projects.MAX_SONG + own.MAX_IMAGES * own.MAX_BYTES)
app.add_middleware(guard.SameOrigin)  # inside Language: its refusal is in the request's language
app.add_middleware(web.Language)
_redirects = dict(x.split("=", 1) for x in (config.env("HOST_REDIRECTS", "") or "").replace(" ", "").split(",")
                  if "=" in x)


if _redirects:
    app.add_middleware(web.HostRedirects, redirects={k.lower(): v for k, v in _redirects.items()})


# Only answer to our own names (the public one, the tailnet / LAN ones, localhost): a page elsewhere cannot point
# a hostname of its own at this server (DNS rebinding) and drive the API from the owner's browser.
# SLIDESONG_ALLOWED_HOSTS="slidesong.example.com,*.example.com,localhost,127.0.0.1,192.168.1.10" lists them ("*": any);
# unset, addresses and home-network names (guard.py).
_hosts = [h.strip() for h in config.env("ALLOWED_HOSTS", "").split(",") if h.strip()]


if _hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_hosts)
else:
    app.add_middleware(guard.LocalNames, also=[*_redirects, *_redirects.values()])


for module in (api_projects, api_system, api_learning, api_images, api_shots, api_media):
    app.include_router(module.router)
web.mount_assets(app)
app.include_router(web.router)  # last: its pages catch every address the API does not
