"""Slidesong has no login: these keep other web sites from using it through the browser of someone who can reach it.

- SameOrigin: a change is only accepted from Slidesong's own page (a form or a script on another site could
  otherwise create or alter things here).
- LocalNames: without SLIDESONG_ALLOWED_HOSTS, only names that a stranger's site cannot point at this server are
  answered to (DNS rebinding, which would let it read the photos as if it were Slidesong's page).

Programs that are not browsers (curl, scripts) send no Origin and are not affected by the first.
"""
import ipaddress
from urllib.parse import urlsplit

from starlette.responses import JSONResponse, PlainTextResponse

from . import i18n
from .i18n import tr

# no one can register these on the internet: they only mean something inside a home network or a VPN
LOCAL_SUFFIXES = (".localhost", ".local", ".lan", ".home", ".home.arpa", ".internal", ".ts.net")
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


def _headers(scope) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}


def host_name(host: str) -> str:
    """The name or address in a Host header, without the port."""
    host = host.strip().lower()
    if host.startswith("["):  # [IPv6]:port
        return host[1:].partition("]")[0]
    return host.partition(":")[0].rstrip(".")


def local_name(name: str) -> bool:
    """An address, a name without dots (a machine of the network) or one under a suffix kept for home networks."""
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return bool(name) and ("." not in name or name.endswith(LOCAL_SUFFIXES))


def same_origin(headers: dict[str, str]) -> bool:
    """Whether a request that changes something comes from our own page, or from no page at all."""
    site = headers.get("sec-fetch-site")  # what the browser says, whatever a proxy does to the other headers
    if site:
        return site in ("same-origin", "none")
    origin = headers.get("origin")  # sent without the above over plain http
    if not origin:
        return True
    o = urlsplit(origin)
    port = {"http": ":80", "https": ":443"}.get(o.scheme, "")

    def plain(x):
        x = x.strip().lower()
        return x[: -len(port)] if port and x.endswith(port) else x
    # X-Forwarded-Host: what a proxy that renames Host was asked for (a page elsewhere cannot set it)
    ours = [headers.get("host", ""), *headers.get("x-forwarded-host", "").split(",")]
    return plain(o.netloc) in {plain(x) for x in ours if x.strip()}


class SameOrigin:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS and not same_origin(_headers(scope)):
            why = tr("Request refused: it does not come from Slidesong's own page. Behind a proxy, the proxy must "
                     "pass on the Host header.")
            await JSONResponse({"detail": why}, status_code=403)(scope, receive, send)
            return
        await self.app(scope, receive, send)


class LocalNames:
    def __init__(self, app, also=()):
        self.app, self.also = app, {host_name(x) for x in also}
        self.said = set()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = _headers(scope)
            name = host_name(headers.get("host", ""))
            if not (local_name(name) or name in self.also):
                if name not in self.said and len(self.said) < 20:
                    self.said.add(name)
                    print(f"Refused a request for the host name {name!r}: if it is yours, list it in SLIDESONG_ALLOWED_HOSTS "
                          "with every other name and address in use")
                i18n.use(headers.get("accept-language"))
                why = tr("Slidesong does not answer to the name «{name}». If it is yours, list it in "
                         "SLIDESONG_ALLOWED_HOSTS with every other name and address you use (see the README).",
                         name=name)
                await PlainTextResponse(why, status_code=400)(scope, receive, send)
                return
        await self.app(scope, receive, send)
