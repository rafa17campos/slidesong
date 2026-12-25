"""The interface: its built files, the pages of the single-page app, and two pieces of the request path
(each request's language, old host names)."""
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import i18n
from . import config
from .i18n import tr
from fastapi import APIRouter

router = APIRouter()


ROOT = Path(__file__).resolve().parent.parent


class Language:
    """Each request's language (its Accept-Language header) for the messages it gets back (i18n.py)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            i18n.use(headers.get(b"accept-language", b"").decode("latin-1"))
        await self.app(scope, receive, send)


class HostRedirects:
    """Old names of this server send people to the new one, same path (SLIDESONG_HOST_REDIRECTS=
    "old.example.com=new.example.com,…"): bookmarks and shared links keep working after a rename."""

    def __init__(self, app, redirects: dict[str, str]):
        self.app, self.redirects = app, redirects

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            host = dict(scope.get("headers") or []).get(b"host", b"").decode("latin-1").split(":")[0].lower()
            to = self.redirects.get(host)
            if to:
                query = scope.get("query_string", b"").decode("latin-1")
                url = f"https://{to}{scope.get('raw_path', b'').decode('latin-1') or scope['path']}"
                code = 301 if scope["method"] in ("GET", "HEAD") else 308
                await RedirectResponse(url + (f"?{query}" if query else ""), status_code=code)(scope, receive, send)
                return
        await self.app(scope, receive, send)


# The interface (React, built from frontend/ into web/): every page of the single-page app gets index.html and
# its router takes it from there.
WEB = Path(config.env("WEB", ROOT / "web"))


class ImmutableFiles(StaticFiles):
    """The interface's build files carry a content hash in their names: cache them for good."""

    def file_response(self, *args, **kwargs):
        r = super().file_response(*args, **kwargs)
        r.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return r


def mount_assets(app):
    """The interface's built files (their names carry a content hash: cached for good)."""
    if (WEB / "assets").is_dir():
        app.mount("/assets", ImmutableFiles(directory=WEB / "assets"), name="web-assets")


@router.get("/favicon.svg", include_in_schema=False)
def favicon():
    return FileResponse(WEB / "favicon.svg", media_type="image/svg+xml", headers={"Cache-Control": "max-age=86400"})


@router.get("/", include_in_schema=False)
@router.get("/learning", include_in_schema=False)
@router.get("/p/{path:path}", include_in_schema=False)
def web_index(path: str = ""):
    f = WEB / "index.html"
    if not f.exists():
        raise HTTPException(404, tr("The interface is not built (cd frontend && npm run build)"))
    return FileResponse(f, media_type="text/html", headers={
        "Cache-Control": "no-cache",
        # not inside another site's page ('self': a backup is downloaded through a frame of our own)
        "Content-Security-Policy": "frame-ancestors 'self'", "X-Frame-Options": "SAMEORIGIN"})
