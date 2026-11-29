"""The project's own images: uploaded or taken from a link, for videos that do not use Immich photos.

Each one is a JPEG in projects/<pid>/images/, so it is copied, backed up and deleted with its project. Its id
looks like an Immich asset id (the same routes, plan and renderer serve both) but starts with eight zeros.
"""
import io
import ipaddress
import json
import re
import secrets
import socket
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import unquote, urljoin

import httpx
from PIL import Image, ImageOps

from . import config

PREFIX = "00000000-"
MAX_BYTES = 30 * 1024 * 1024
MAX_SIDE = 4096
MAX_PIXELS = 100_000_000  # decoding takes 3 bytes or more per pixel
MAX_IMAGES = 60
SIZES = {"preview": 1440, "thumbnail": 250}
_extra_roots: list[Path] = []  # the GPU worker keeps the ones sent with a job in the job's folder


class BadImage(ValueError):
    """Why an image cannot be added (an English message for i18n.tr)."""


def is_own(asset_id: str) -> bool:
    return bool(asset_id) and asset_id.startswith(PREFIX)


def new_id() -> str:
    return PREFIX + str(uuid.UUID(bytes=secrets.token_bytes(16), version=4))[len(PREFIX):]


@contextmanager
def root(folder: Path):
    """Also look for images in `folder` meanwhile."""
    _extra_roots.append(Path(folder))
    try:
        yield
    finally:
        _extra_roots.remove(Path(folder))


def path(asset_id: str) -> Path | None:
    """The image's file. Duplicated projects keep the ids, so any copy will do."""
    try:
        if not is_own(asset_id) or str(uuid.UUID(asset_id)) != asset_id:
            return None
    except ValueError:
        return None
    for d in [*_extra_roots, *(config.DATA / "projects").glob("*/images")]:
        f = d / f"{asset_id}.jpg"
        if f.is_file():
            return f
    return None


def add(project_dir: Path, data: bytes, name: str) -> str:
    """Store an image upright, in sRGB and as JPEG; returns its id."""
    from . import render  # its opener also reads HEIC; imported late (render imports immich, which imports this)
    if len(data) > MAX_BYTES:
        raise BadImage("The image is too big (30 MB at most)")
    try:
        im = render._open(data)  # reads the header only
        if im.width * im.height > MAX_PIXELS:
            raise BadImage("The image has too many pixels (100 megapixels at most)")
        if im.format == "JPEG":
            im.draft("RGB", (MAX_SIDE, MAX_SIDE))  # a big one is decoded smaller already
        im.load()
        icc = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        if "A" in im.getbands() or "transparency" in im.info:  # see-through parts on black, like the video's bars
            im = Image.alpha_composite(Image.new("RGBA", im.size, (0, 0, 0, 255)), im.convert("RGBA"))
        elif icc:
            im.info["icc_profile"] = icc
        im = render.to_srgb(im)
        im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    except BadImage:
        raise
    except Exception:
        raise BadImage("That file is not an image that can be read") from None
    folder = project_dir / "images"
    folder.mkdir(exist_ok=True)
    aid = new_id()
    im.save(folder / f"{aid}.jpg", "JPEG", quality=95, subsampling=0)
    (folder / f"{aid}.json").write_text(json.dumps({"name": safe_name(name)}))
    return aid


def safe_name(name: str) -> str:
    """A .jpg file name any system can extract from the editable export."""
    stem = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", Path(name or "").stem)[:60].strip(" .")
    return (stem or "image") + ".jpg"


def remove(project_dir: Path, asset_id: str):
    for suffix in (".jpg", ".json"):
        (project_dir / "images" / f"{asset_id}{suffix}").unlink(missing_ok=True)


def info(asset_id: str) -> dict | None:
    """What immich._info_one says of an Immich asset."""
    f = path(asset_id)
    if not f:
        return None
    with Image.open(f) as im:
        w, h = im.size
    try:
        name = json.loads(f.with_suffix(".json").read_text())["name"]
    except (OSError, ValueError, KeyError):
        name = f.name
    return {"people": set(), "date": None, "fav": False, "name": name, "w": w, "h": h, "duplicateId": None,
            "mime": "image/jpeg", "place": [], "latlon": (None, None), "camera": None, "type": "IMAGE",
            "duration": 0.0}


def meta(asset_id: str) -> dict | None:
    """What a project keeps of the image in its «assets»."""
    i = info(asset_id)
    return i and {"id": asset_id, "date": None, "fav": False, "name": i["name"], "w": i["w"], "h": i["h"],
                  "faces": [], "video": False, "duration": 0.0}


def fetch(asset_id: str, kind: str) -> tuple[bytes, str] | None:
    f = path(asset_id)
    if not f or kind not in ("original", *SIZES):
        return None
    if kind == "original":
        return f.read_bytes(), "image/jpeg"
    with Image.open(f) as im:
        im.thumbnail((SIZES[kind], SIZES[kind]), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
    return buf.getvalue(), "image/jpeg"


def spread(p: dict, again=False):
    """Give every shot one of the project's images, in turns and without showing the same one twice in a row
    when there are others. Pinned shots keep theirs. `again`: start with another image than last time."""
    images, slots = p.get("images") or [], p.get("slots") or []
    fixed = [s.get("asset") if s.get("locked") and s.get("asset") in images else None for s in slots]
    turn, last = 0, None
    if again:
        now = next((s.get("asset") for s, keep in zip(slots, fixed) if not keep), None)
        turn = images.index(now) + 1 if now in images else 0
    for i, s in enumerate(slots):
        for k in ("alts", "burst", "burst_best", "why", "clip_start"):
            s.pop(k, None)
        if s.get("join"):  # it lengthens the image before it
            s["asset"], s["locked"] = None, False
            continue
        a = fixed[i]
        if not a:
            s["locked"] = False
            after = fixed[i + 1] if i + 1 < len(slots) else None
            order = [images[(turn + k) % len(images)] for k in range(len(images))]
            a = next((x for x in order if x not in (last, after)), None) or \
                next((x for x in order if x != last), order[0] if order else None)
            if a:
                turn = images.index(a) + 1
        s["asset"] = last = a
    p.setdefault("assets", {}).update({a: m for a in images if (m := meta(a))})


# ---------------- from a link ----------------
def _public_addresses(host: str, port: int) -> list[str]:
    """The addresses of `host`, all of them on the internet. Names that lead into the home network are refused: the link must not
    make the server read what only it can reach."""
    try:
        found = [ipaddress.ip_address(x[4][0].split("%")[0]) for x in socket.getaddrinfo(host, port,
                                                                                         type=socket.SOCK_STREAM)]
    except (OSError, ValueError):
        raise BadImage("Couldn't download that link") from None
    if not found or not all(ip.is_global for ip in found):
        raise BadImage("Only links to the internet can be used")
    return list(dict.fromkeys(str(ip) for ip in found))


def _connect(client: httpx.Client, u: httpx.URL, deadline: float) -> httpx.Response:
    """Ask for `u` at one of the addresses just checked (the name could resolve elsewhere a moment later), the
    next one if it cannot be reached (IPv6 without a route, a server that is down)."""
    addresses = _public_addresses(u.host, u.port or (443 if u.scheme == "https" else 80))
    for k, ip in enumerate(addresses):
        req = client.build_request("GET", u.copy_with(host=ip),
                                   headers={"Host": u.netloc.decode("ascii"), "User-Agent": "Slidesong",
                                            "Accept": "image/*,*/*;q=0.5"},
                                   extensions={"sni_hostname": u.host})
        try:
            return client.send(req, stream=True)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            if k == len(addresses) - 1 or time.monotonic() > deadline:
                raise


def download(url: str) -> tuple[bytes, str]:
    """(bytes, file name) behind an http(s) link."""
    url = url.strip()
    deadline = time.monotonic() + 45
    try:
        with httpx.Client(timeout=httpx.Timeout(20, connect=7), trust_env=False) as client:
            for _ in range(5):
                u = httpx.URL(url)
                if u.scheme not in ("http", "https") or not u.host:
                    raise BadImage("Paste a link that starts with http:// or https://")
                r = _connect(client, u, deadline)
                try:
                    if r.is_redirect and r.headers.get("location"):
                        url = urljoin(url, r.headers["location"])
                        continue
                    if r.status_code != 200:
                        raise BadImage("Couldn't download that link")
                    if r.headers.get("content-type", "").startswith("text/"):
                        raise BadImage("That link is a web page, not an image: copy the image's own address")
                    data = bytearray()
                    for chunk in r.iter_bytes(1 << 16):
                        data += chunk
                        if len(data) > MAX_BYTES:
                            raise BadImage("The image is too big (30 MB at most)")
                        if time.monotonic() > deadline:
                            raise BadImage("Couldn't download that link")
                    return bytes(data), unquote(u.path.rsplit("/", 1)[-1]) or u.host
                finally:
                    r.close()
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):
        raise BadImage("Couldn't download that link") from None
    raise BadImage("Couldn't download that link")
