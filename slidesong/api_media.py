"""API: photos and videos for the page and the worker, and the project's files (song, videos, exports)."""
import hmac
import re

from fastapi import Header, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

from . import immich, remote
from .i18n import tr
from fastapi import APIRouter
from . import media, store, views

router = APIRouter()


def _is_worker(authorization: str) -> bool:
    """The GPU worker's token (bytes: compare_digest refuses str with anything but ASCII)."""
    return bool(remote.TOKEN) and hmac.compare_digest(authorization.encode(), f"Bearer {remote.TOKEN}".encode())


@router.get("/api/assets/{aid}/{kind}")
def api_asset(aid: str, kind: str, request: Request, authorization: str = Header("")):
    if kind == "video" and not _is_worker(authorization):
        # the browser gets the light H.264 preview (the worker, with its token, the original below)
        if not immich.UUID_RE.match(aid):
            raise HTTPException(404)
        f = media.clip_preview(aid)
        if not f:
            raise HTTPException(404, tr("Couldn't prepare the video"))
        return FileResponse(f, media_type="video/mp4", headers={"Cache-Control": "private, max-age=86400"})
    if kind == "video":  # original MP4 of a video asset, with Range support (render worker)
        if not immich.UUID_RE.match(aid):
            raise HTTPException(404)
        up = immich.video_stream(aid, request.headers.get("range"))
        if up.status_code not in (200, 206):
            up.close()
            raise HTTPException(404)
        headers = {k: v for k, v in up.headers.items()
                   if k.lower() in ("content-range", "accept-ranges", "content-length", "content-type")}

        def body():
            try:
                yield from up.iter_bytes(1 << 20)
            finally:
                up.close()
        return StreamingResponse(body(), status_code=up.status_code, headers=headers,
                                 media_type=up.headers.get("content-type", "video/mp4"))
    if kind == "original":  # worker only
        if not _is_worker(authorization):
            raise HTTPException(401)
        if ((immich._info_one(aid) if immich.UUID_RE.match(aid) else None) or {}).get("type") == "VIDEO":
            raise HTTPException(404)  # a whole video read into memory for nothing (photos only here)
    elif kind not in ("thumbnail", "preview"):
        raise HTTPException(404)
    got = immich.fetch(aid, kind)
    if not got:
        raise HTTPException(404)
    return Response(got[0], media_type=got[1], headers={"Cache-Control": "private, max-age=86400"})


@router.get("/api/projects/{pid}/files/{name}")
def api_file(pid: str, name: str):
    d = store.pdir(pid)
    if not re.fullmatch(r"(song\.\w+|[\w.-]+\.mp4|[\w.-]+-editable\.zip)", name):
        raise HTTPException(404)
    sub = "exports" if name.endswith(".zip") else "snips" if name.startswith("snip-") else "renders"
    f = d / name if name.startswith("song.") else d / sub / name
    if not f.exists():
        raise HTTPException(404)
    # the song keeps its name when replaced: never let the browser reuse the old one
    return FileResponse(f, headers={"Cache-Control": "no-cache"} if name.startswith("song.") else None)


@router.delete("/api/projects/{pid}/files/{name}")
def api_delete_file(pid: str, name: str):
    """Delete a rendered video or an editable export of the project."""
    d = store.pdir(pid)
    if not re.fullmatch(r"([\w.-]+\.mp4|[\w.-]+-editable\.zip)", name) or name.startswith("snip-"):
        raise HTTPException(404)
    key, sub = ("exports", "exports") if name.endswith(".zip") else ("renders", "renders")
    (d / sub / name).unlink(missing_ok=True)
    return views.reply(store.update(pid, lambda p: p.update({key: [r for r in p.get(key, []) if r.get("file") != name]})))
