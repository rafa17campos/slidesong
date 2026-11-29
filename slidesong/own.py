"""The project's own images: uploaded or taken from a link, for videos that do not use Immich photos.

Each one is a JPEG in projects/<pid>/images/, so it is copied, backed up and deleted with its project. Its id
looks like an Immich asset id (the same routes, plan and renderer serve both) but starts with eight zeros.
"""
import io
import ipaddress
import json
import secrets
import socket
import time
import uuid
from pathlib import Path
from urllib.parse import unquote, urljoin

import httpx
from PIL import Image, ImageOps

from . import config

PREFIX = "00000000-"
MAX_BYTES = 30 * 1024 * 1024
MAX_SIDE = 4096
MAX_IMAGES = 60
SIZES = {"preview": 1440, "thumbnail": 250}
_extra_roots: list[Path] = []  # the GPU worker keeps the ones sent with a job in the job's folder


class BadImage(ValueError):
    """Why an image cannot be added (an English message for i18n.tr)."""


def is_own(asset_id: str) -> bool:
    return bool(asset_id) and asset_id.startswith(PREFIX)


def new_id() -> str:
    return PREFIX + str(uuid.UUID(bytes=secrets.token_bytes(16), version=4))[len(PREFIX):]


def add_root(folder: Path):
    _extra_roots.append(Path(folder))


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
        im = render._open(data)
        im.load()
        icc = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        if "A" in im.getbands() or "transparency" in im.info:  # see-through parts on black, like the video's bars
            im = Image.alpha_composite(Image.new("RGBA", im.size, (0, 0, 0, 255)), im.convert("RGBA"))
        elif icc:
            im.info["icc_profile"] = icc
        im = render.to_srgb(im)
        im.thumbnail((MAX_SIDE, MAX_SIDE), Image.LANCZOS)
    except Exception:
        raise BadImage("That file is not an image that can be read") from None
    folder = project_dir / "images"
    folder.mkdir(exist_ok=True)
    aid = new_id()
    im.save(folder / f"{aid}.jpg", "JPEG", quality=95, subsampling=0)
    (folder / f"{aid}.json").write_text(json.dumps({"name": Path(name or "image").stem[:80] + ".jpg"}))
    return aid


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


def spread(p: dict):
    """Give every shot one of the project's images, in turns and without showing the same one twice in a row
    when there are others. Pinned shots keep theirs."""
    images, slots = p.get("images") or [], p.get("slots") or []
    fixed = [s.get("asset") if s.get("locked") and s.get("asset") in images else None for s in slots]
    turn, last = 0, None
    for i, s in enumerate(slots):
        for k in ("alts", "burst", "burst_best", "why", "clip_start"):
            s.pop(k, None)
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
def _public_address(host: str, port: int) -> str:
    """An address of `host` on the internet. Names that lead into the home network are refused: the link must not
    make the server read what only it can reach."""
    try:
        found = [ipaddress.ip_address(x[4][0].split("%")[0]) for x in socket.getaddrinfo(host, port,
                                                                                         type=socket.SOCK_STREAM)]
    except (OSError, ValueError):
        raise BadImage("Couldn't download that link") from None
    if not found or not all(ip.is_global for ip in found):
        raise BadImage("Only links to the internet can be used")
    return str(found[0])


def download(url: str) -> tuple[bytes, str]:
    """(bytes, file name) behind an http(s) link."""
    url = url.strip()
    deadline = time.monotonic() + 45
    try:
        with httpx.Client(timeout=20, trust_env=False) as client:
            for _ in range(5):
                u = httpx.URL(url)
                if u.scheme not in ("http", "https") or not u.host:
                    raise BadImage("Paste a link that starts with http:// or https://")
                ip = _public_address(u.host, u.port or (443 if u.scheme == "https" else 80))
                # connect to the address just checked (the name could resolve elsewhere a moment later)
                req = client.build_request("GET", u.copy_with(host=ip),
                                           headers={"Host": u.netloc.decode("ascii"), "User-Agent": "Slidesong",
                                                    "Accept": "image/*,*/*;q=0.5"},
                                           extensions={"sni_hostname": u.host})
                r = client.send(req, stream=True)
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
