"""API: the images of a project of its own images (own.py)."""

from fastapi import File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from . import own
from .i18n import tr
from fastapi import APIRouter
from . import store, views

router = APIRouter()


def _for_images(pid):
    p = store.editable(store.load(pid))
    if p.get("source") != "own":
        raise HTTPException(409, tr("This project uses Immich photos"))
    return p


def _check_room(pid, count):
    if len(_for_images(pid).get("images") or []) + count > own.MAX_IMAGES:
        raise HTTPException(400, tr("Too many images"))


def _add_images(pid, items):
    """Store each (bytes, name) and share them among the shots. All or none. `items` may be read one at a time."""
    d = store.pdir(pid)
    ids = []

    def f(p):
        p["images"] = [*(p.get("images") or []), *ids]
        own.spread(p)
    try:
        for data, name in items:
            ids.append(own.add(d, data, name))
        return views.reply(store.update(pid, f, undo="add images"))
    except Exception as e:
        for aid in ids:
            own.remove(d, aid)
        if isinstance(e, own.BadImage):
            raise HTTPException(400, tr(str(e)))
        raise


@router.post("/api/projects/{pid}/images")
async def api_add_images(pid: str, files: list[UploadFile] = File(...)):
    _check_room(pid, len(files))
    items = ((f.file.read(own.MAX_BYTES + 1), f.filename) for f in files)  # one in memory at a time
    return await run_in_threadpool(_add_images, pid, items)


class ImageLink(BaseModel):
    url: str = Field(..., max_length=4000)


@router.post("/api/projects/{pid}/images/link")
def api_add_image_link(pid: str, link: ImageLink):
    _check_room(pid, 1)
    try:
        got = own.download(link.url)
    except own.BadImage as e:
        raise HTTPException(400, tr(str(e)))
    return _add_images(pid, [got])


@router.delete("/api/projects/{pid}/images/{aid}")
def api_remove_image(pid: str, aid: str):
    """Takes it out of the video. The file stays with the project, so that undo can bring it back."""
    _for_images(pid)

    def f(p):
        if aid not in (p.get("images") or []):
            raise HTTPException(404, tr("That image is not in this project"))
        p["images"] = [a for a in p["images"] if a != aid]
        own.spread(p)
    return views.reply(store.update(pid, f, undo="remove an image"))
