"""Immich access.

- Almost everything goes through the public API (read-only API key): people, searches, faces, thumbnails, originals.
- Optional: CLIP vectors from `smart_search` through a Postgres role that can ONLY read that table
  (IMMICH_VEC_DSN). Vectors are only requested for assets the API already returned (Immich permissions hold).
  If it is not configured or fails, the app works without vectors (simpler suggestions).
- Text embeddings come from Immich's ML service (to compare against the vectors).
"""
import itertools
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

import httpx
import numpy as np
from . import config, own
from . import i18n

IMMICH_URL = os.environ.get("IMMICH_URL", "http://127.0.0.1:2283").rstrip("/")
API_KEY = os.environ.get("IMMICH_API_KEY", "")
VEC_DSN = os.environ.get("IMMICH_VEC_DSN", "")
ML_URLS = [u for u in os.environ.get("IMMICH_ML_URLS", "http://immich-machine-learning:3003").split(",") if u]
IMAGES_URL = config.env("IMAGES_URL", "").rstrip("/")
CLIP_MODEL = os.environ.get("IMMICH_CLIP_MODEL", "nllb-clip-large-siglip__mrl")

UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

# retries: a connection that fails to open is tried again (twice), never a request that was sent
_client = httpx.Client(base_url=IMMICH_URL + "/api", headers={"x-api-key": API_KEY}, timeout=60,
                       transport=httpx.HTTPTransport(retries=2, limits=httpx.Limits(max_connections=32,
                                                                                    max_keepalive_connections=16)))
# GPU worker without an Immich key of its own: photos through the Slidesong app (one client, its connections reused)
_images_client = httpx.Client(timeout=120, transport=httpx.HTTPTransport(retries=2))
_pool = ThreadPoolExecutor(max_workers=12)


def _get(path, **params):
    r = _client.get(path, params=params)
    r.raise_for_status()
    return r.json()


def _post(path, body):
    r = _client.post(path, json=body)
    r.raise_for_status()
    return r.json()


def parse_date(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


class _Unusable(Exception):
    def __init__(self, kind: str, why: str):
        self.kind, self.why = kind, why


def _ask(method, path, *, optional=False, **kw):
    """One request of the check. `optional`: about one photo, so only a refusal counts (its thumbnail may simply
    not be made yet)."""
    r = _client.request(method, path, timeout=8, **kw)
    why = f"{method} {path}: HTTP {r.status_code}"
    if r.status_code in (401, 403):
        raise _Unusable("key" if r.status_code == 401 else "permission", why)
    if r.status_code != 200 and not optional:  # 5xx: Immich, or the proxy in front of it, is down or restarting
        raise _Unusable("unreachable" if r.status_code >= 500 else "error", why)
    return r


def _check():
    """Ask for something with each permission the key needs, except asset.download (a whole original)."""
    if "people" not in _ask("GET", "/people", params={"page": 1, "size": 1}).json():  # person.read
        raise _Unusable("error", "GET /people: not Immich's answer")
    found = _ask("POST", "/search/metadata", json={"size": 1}).json()["assets"]  # asset.read
    _ask("GET", "/albums")  # album.read
    if found.get("items"):  # an empty library has no photo to try the others on
        aid = found["items"][0]["id"]
        _ask("GET", f"/assets/{aid}/thumbnail", params={"size": "thumbnail"}, optional=True)  # asset.view
        _ask("GET", "/faces", params={"id": aid}, optional=True)  # face.read


_last_problem = None


def problem() -> str | None:
    """Why Immich cannot be used right now (None: it can): "unreachable", "key" (refused), "permission" (the key
    lacks one it needs) or "error" (something else answered). The log says what showed it, when it changes."""
    global _last_problem
    kind, why = None, ""
    try:
        _check()
    except _Unusable as e:
        kind, why = e.kind, e.why
    except httpx.HTTPError as e:
        kind, why = "unreachable", f"{type(e).__name__}: {e}"
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        kind, why = "error", f"unexpected answer, {type(e).__name__}"
    if kind != _last_problem:
        _last_problem = kind
        print(f"Immich at {IMMICH_URL}: {kind} ({why})" if kind else f"Immich at {IMMICH_URL}: answering again")
    return kind


# ---------- metadata cache (filled by searches) ----------
_info: dict[str, dict] = {}
_info_lock = threading.Lock()


def old_camera(aid):
    """Keep a known camera make when an item without exifInfo (e.g. from a search without exif) refreshes it."""
    return _info.get(aid, {}).get("camera", "?")


def _remember(item):
    with _info_lock:
        old_people = _info.get(item["id"], {}).get("people", set())
        _info[item["id"]] = {
            "people": set(old_people),
            "date": item.get("localDateTime"), "fav": bool(item.get("isFavorite")),
            "name": item.get("originalFileName"), "w": item.get("width"), "h": item.get("height"),
            "duplicateId": item.get("duplicateId"), "mime": item.get("originalMimeType"),
            "place": [x for x in ((item.get("exifInfo") or {}).get(k) for k in ("city", "state", "country")) if x],
            "latlon": ((item.get("exifInfo") or {}).get("latitude"), (item.get("exifInfo") or {}).get("longitude")),
            "camera": (item.get("exifInfo") or {}).get("make") if item.get("exifInfo") else old_camera(item["id"]),
            "type": item.get("type"), "duration": parse_duration(item.get("duration")),
        }


def parse_duration(d):
    """Immich video duration (milliseconds or 'H:MM:SS.ffffff') in seconds; 0 for photos."""
    if d in (None, "", 0):
        return 0.0
    if isinstance(d, (int, float)):
        return float(d) / 1000.0
    try:
        h, m, sec = str(d).split(":")
        return int(h) * 3600 + int(m) * 60 + float(sec)
    except ValueError:
        return 0.0


# ---------- people ----------
_people_cache = {"t": 0, "data": []}
_cand_cache: dict = {}  # (people, from, to) -> (time, result); the swap dialog reuses it
# one-day pools (the edit plan's same-day partners, a hand-picked photo's burst): many small ones, kept apart so they
# do not push the project's big pool out of _cand_cache
_day_cand_cache: dict = {}
CAND_TTL = 300
DAY_CAND_KEEP, DAY_CAND_PHOTOS = 64, 20000  # one-day pools kept: so many, with so many photos (and vectors) in all


def _cand_trim(cache, keep, photos=None):
    """Drop the pools past CAND_TTL, then the oldest while more than `keep` (or than `photos` photos) are left."""
    now = time.time()
    for k, (t, _) in list(cache.items()):
        if now - t >= CAND_TTL:
            cache.pop(k, None)
    while cache:
        items = list(cache.items())
        if len(items) <= keep and (photos is None or sum(len(v[1][0]) for _, v in items) <= photos):
            break
        cache.pop(min(items, key=lambda kv: kv[1][0])[0], None)


def people(limit=80):
    if time.time() - _people_cache["t"] > 600:
        out, page = [], 1
        while True:
            d = _get("/people", page=page, size=500, withHidden="false")
            out += [p for p in d.get("people", []) if p.get("name")]
            if not d.get("hasNextPage"):
                break
            page += 1
        _people_cache.update(t=time.time(), data=out)
    seen, res = set(), []
    for p in _people_cache["data"]:
        if p["name"] not in seen:
            seen.add(p["name"])
            res.append({"name": p["name"], "count": None})
    return res[:limit]


def person_ids(names):
    people()
    names = set(names or [])
    return [p["id"] for p in _people_cache["data"] if p["name"] in names]


def _person_groups(names, together=False):
    """The `personIds` to search for, one search per group (Immich wants every id of a search in the photo):
    each person on their own (any of them), or all the names at once (together). A name that Immich holds
    twice counts as either of the two. No groups = some name is unknown, so nothing can match."""
    if not together:
        return [[i] for i in person_ids(names)]
    each = [person_ids([n]) for n in sorted(set(names or []))]
    return [list(g) for g in itertools.product(*each)] if each else []


# ---------- searches ----------
def widen(date_from, date_to):
    """The range to ask Immich for: it compares instants in UTC and a photo's day is the local one where it was
    taken, so a day more on each side, then filtered with taken_between."""
    def shift(d, n):
        return d and (date.fromisoformat(d) + timedelta(days=n)).isoformat()
    return shift(date_from, -1), shift(date_to, 1)


def taken_between(taken, date_from, date_to):
    """Whether a photo's local date (`localDateTime`) is within those days, both included; no days, any date."""
    if not date_from and not date_to:
        return True
    day = str(taken or "")[:10]
    return bool(day) and (not date_from or day >= date_from) and (not date_to or day <= date_to)


def _date_filters(date_from, date_to):
    """Immich's filters for those local days, a day wider on each side: what it answers goes through taken_between."""
    date_from, date_to = widen(date_from, date_to)
    f = {}
    if date_from:
        f["takenAfter"] = f"{date_from}T00:00:00.000Z"
    if date_to:
        f["takenBefore"] = f"{date_to}T23:59:59.999Z"
    return f


def _metadata_pages(body):
    """A metadata search, one page (list of items) at a time."""
    page = 1
    while page:
        d = _post("/search/metadata", {**body, "page": page, "size": 1000})["assets"]
        yield d["items"]
        page = int(d["nextPage"]) if d.get("nextPage") else None


def _metadata_all(body):
    return [it for items in _metadata_pages(body) for it in items]


# ---------- every video of the library ----------
# Immich finds faces in a video's preview only, so most videos of someone have nobody named: the videos are listed
# once for everybody (with the people named in each) and matched by day to the people's photos.
VIDEO_INDEX_TTL = 1800  # s: thousands of videos take a few seconds to list
_videos = {"t": 0.0, "items": []}
_videos_lock = threading.Lock()
_days_cache: dict = {}  # (people, from, to) -> (time, local days with a photo of any of them)


def _compact_video(it):
    """What candidates() and _remember() need of a listed video, and the ids of the named people in it."""
    ex = it.get("exifInfo")
    keep = ("id", "type", "localDateTime", "fileCreatedAt", "isFavorite", "originalFileName", "width", "height",
            "duplicateId", "originalMimeType", "duration")
    return {**{k: it.get(k) for k in keep},
            "exifInfo": {k: ex.get(k) for k in ("city", "state", "country", "latitude", "longitude", "make")}
            if ex else None,
            "people": [p["id"] for p in it.get("people") or [] if p.get("name")]}


def library_videos():
    """Every video of the timeline (compact), listed once and kept VIDEO_INDEX_TTL; callers that come while it is
    being listed wait for that listing."""
    with _videos_lock:
        if time.time() - _videos["t"] >= VIDEO_INDEX_TTL:
            items = []
            for page in _metadata_pages({"type": "VIDEO", "visibility": "timeline", "withExif": True,
                                         "withPeople": True}):
                items += [_compact_video(it) for it in page]
            _videos.update(t=time.time(), items=items)
        return _videos["items"]


def _taken_in(item, date_from, date_to):
    return taken_between(item.get("localDateTime"), date_from, date_to)


def _day(item):
    return (item.get("localDateTime") or "")[:10]


def people_videos(people_names, date_from=None, date_to=None, together=False, days=()):
    """[(video, names of the people Immich named in it)] in the date range: with no people, every video; else those
    where it named any of the people (all of them, if together) and, unless together, the others taken on one of
    `days` or of the days of those named ones. Of these, a video where it named only other people carries their
    names, so the suggestion takes it for a stranger's (it rarely picks one) while the chooser still lists it."""
    vids = [v for v in library_videos() if _taken_in(v, date_from, date_to)]
    if not people_names:
        return [(v, set()) for v in vids]
    ids_of = {n: set(person_ids([n])) for n in set(people_names)}
    out = []
    for v in vids:
        named = {n for n, ids in ids_of.items() if ids & set(v["people"])}
        if named and (not together or len(named) == len(ids_of)):
            out.append((v, named))
    if not together:
        days = set(days) | {_day(v) for v, _ in out}
        taken = {v["id"] for v, _ in out}
        name_of = {p["id"]: p["name"] for p in _people_cache["data"]}
        out += [(v, {name_of[p] for p in v["people"] if p in name_of}) for v in vids
                if v["id"] not in taken and _day(v) in days]
    return out


def people_days(people_names, date_from=None, date_to=None):
    """Local days (YYYY-MM-DD) with a photo or a named video of any of the people in the range; kept
    VIDEO_INDEX_TTL."""
    key = (tuple(sorted(people_names)), date_from, date_to)
    hit = _days_cache.get(key)
    if hit and time.time() - hit[0] < VIDEO_INDEX_TTL:
        return hit[1]
    days = set()
    for g in _person_groups(people_names):
        for page in _metadata_pages({"visibility": "timeline", "type": "IMAGE", "personIds": g,
                                     **_date_filters(date_from, date_to)}):
            days.update(_day(it) for it in page if _taken_in(it, date_from, date_to))
    ids = set(person_ids(people_names))
    days.update(_day(v) for v in library_videos() if set(v["people"]) & ids and _taken_in(v, date_from, date_to))
    days.discard("")
    while len(_days_cache) >= 8:
        _days_cache.pop(min(_days_cache, key=lambda k: _days_cache[k][0]))
    _days_cache[key] = (time.time(), days)
    return days


def candidates(people_names, date_from=None, date_to=None, videos=False, together=False):
    """Photos (and videos if asked) of any of the people (all of them in each, if together) taken on the days of the
    range (local days, where each was taken).
    The videos are those of people_videos(): with people, also those where Immich named nobody taken on a day the
    people were photographed (unless together). Returns ids, dates, favorites and vectors (or None)."""
    base = {"visibility": "timeline", "withExif": True, **_date_filters(date_from, date_to)}
    groups = _person_groups(people_names, together)
    if people_names and not groups:
        return [], [], np.zeros(0, bool), None
    key = (tuple(sorted(people_names or [])), date_from, date_to, videos, together)
    day = bool(date_from and date_from == date_to)
    cache, keep, photos = (_day_cand_cache, DAY_CAND_KEEP, DAY_CAND_PHOTOS) if day else (_cand_cache, 4, None)
    # expired pools go on every look (at either cache), not only when another one comes in
    _cand_trim(_day_cand_cache, DAY_CAND_KEEP, DAY_CAND_PHOTOS)
    _cand_trim(_cand_cache, 4)
    hit = cache.get(key)
    if hit and time.time() - hit[0] < CAND_TTL:
        return hit[1]
    name_of = {p["id"]: p["name"] for p in _people_cache["data"]}
    groups = groups or [None]
    seen, members = {}, {}
    for g in groups:
        for it in _metadata_all({**base, "type": "IMAGE", **({"personIds": g} if g else {})}):
            if not _taken_in(it, date_from, date_to):
                continue
            if it["id"] not in seen:
                seen[it["id"]] = it
                _remember(it)
            if g:
                members.setdefault(it["id"], set()).update(name_of.get(i) for i in g)
    if videos:
        for v, names in people_videos(people_names, date_from, date_to, together, {_day(it) for it in seen.values()}):
            if v["id"] not in seen:
                seen[v["id"]] = v
                _remember(v)
            if names:
                members.setdefault(v["id"], set()).update(names)
    for a, names in members.items():
        _info[a].setdefault("people", set()).update(names)
    ids = list(seen)
    dates = [parse_date(seen[a]["localDateTime"]) for a in ids]
    favs = np.array([bool(seen[a].get("isFavorite")) for a in ids])
    result = (ids, dates, favs, vectors(ids))
    # each entry holds the pool's CLIP vectors (tens of MB for big pools): keep only a few, fresh ones
    cache[key] = (time.time(), result)
    _cand_trim(cache, keep, photos)
    return result


def albums():
    return [{"id": a["id"], "name": a["albumName"], "count": a.get("assetCount", 0)}
            for a in sorted(_get("/albums"), key=lambda a: a.get("albumName", "").lower())]


def album_assets(album_id):
    """Ids of the photos in an Immich album (their metadata is remembered for scoring)."""
    if not album_id or not UUID_RE.match(album_id):
        return []
    items = _get(f"/albums/{album_id}").get("assets")
    if items is None:  # Immich 3 no longer lists them in the album: they are searched for
        items = _metadata_all({"albumIds": [album_id], "type": "IMAGE", "withExif": True})
    out = []
    for it in items:
        if it.get("type") == "IMAGE" and not it.get("isTrashed"):
            _remember(it)
            out.append(it["id"])
    return out


def assets_by_ids(asset_ids):
    """Same shape as candidates() for an explicit list of photos (album, pasted links)."""
    ids = [a for a in asset_ids if _info_one(a)]
    dates = [parse_date(_info[a]["date"]) for a in ids]
    favs = np.array([bool(_info[a]["fav"]) for a in ids])
    return ids, dates, favs, vectors(ids)


SEARCH_PAGES = 5  # asked for at most, when some matches are left out afterwards


def _closest(body, limit, keep=None):
    """The `limit` closest matches of a text search that `keep` lets through (they are looked for further down the
    list, up to a point: after that, fewer)."""
    size, pages = (limit, 1) if keep is None else (min(1000, max(250, limit * 4)), SEARCH_PAGES)
    out, page = [], 1
    while page and page <= pages and len(out) < limit:
        d = _post("/search/smart", {**body, "size": size, "page": page})["assets"]
        out += [it for it in d["items"] if keep is None or keep(it)]
        page = int(d["nextPage"]) if d.get("nextPage") else None
    for it in out[:limit]:
        _remember(it)
    return [it["id"] for it in out[:limit]]


def search(text, people_names=None, date_from=None, date_to=None, limit=60, exclude=(), videos=False,
           together=False):
    """Ids of the `limit` closest matches of a text taken on the days of the range (local days, as candidates())."""
    base = {"query": text, "language": i18n.lang(), "visibility": "timeline", **({} if videos else {"type": "IMAGE"}),
            **_date_filters(date_from, date_to)}
    in_range = (lambda it: _taken_in(it, date_from, date_to)) if date_from or date_to else None
    groups = _person_groups(people_names, together) if people_names else []
    if people_names and not groups:  # nobody Immich knows: nothing of theirs (as candidates())
        return []
    lists = []
    for g in groups or [None]:
        lists.append(_closest({**base, **({"personIds": g} if g else {})}, limit, in_range))
    if videos and groups and not together:
        # Immich rarely knows who is in a video (it finds faces in its preview only): the other videos taken on a day
        # the people were photographed come too, as people_videos() takes them
        lists.append(_closest({**base, "type": "VIDEO"}, limit,
                              lambda it: _day(it) in people_days(people_names, date_from, date_to)))
    # interleave the results of each group (any of the people)
    out, seen, ex = [], set(), set(exclude)
    for k in range(max((len(l) for l in lists), default=0)):
        for l in lists:
            if k < len(l) and l[k] not in seen and l[k] not in ex:
                seen.add(l[k])
                out.append(l[k])
    return out[:limit]


# ---------- faces and metadata ----------
_faces_cache: dict[str, list] = {}


def _faces_one(aid):
    if own.is_own(aid):
        return []
    if aid in _faces_cache:
        return _faces_cache[aid]
    try:
        fl = _get("/faces", id=aid)
    except httpx.HTTPError:
        return []  # Immich hiccup: no faces this time, but do not remember "none" (it would stick for good)
    out = []
    for f in fl:
        w, h = f.get("imageWidth"), f.get("imageHeight")
        if not w or not h:
            continue
        out.append({"box": [f["boundingBoxX1"] / w, f["boundingBoxY1"] / h, f["boundingBoxX2"] / w, f["boundingBoxY2"] / h],
                    "person": (f.get("person") or {}).get("name"), "person_id": (f.get("person") or {}).get("id")})
    _faces_cache[aid] = out
    return out


def faces(asset_ids, people_names=None):
    sel = set(people_names or [])
    res = dict(zip(asset_ids, _pool.map(_faces_one, asset_ids)))
    return {a: [{"box": f["box"], "selected": f["person"] in sel} for f in fl] for a, fl in res.items()}


def _info_one(aid):
    if own.is_own(aid):
        return own.info(aid)
    if aid not in _info:
        try:
            _remember(_get(f"/assets/{aid}"))
        except httpx.HTTPError:
            return None
    return _info.get(aid)


def asset_meta(asset_ids, people_names=None):
    asset_ids = [a for a in asset_ids if UUID_RE.match(a)]
    infos = dict(zip(asset_ids, _pool.map(_info_one, asset_ids)))
    fc = faces([a for a in asset_ids if infos.get(a)], people_names)
    out = {}
    for a, inf in infos.items():
        if inf:
            out[a] = {"id": a, "date": inf["date"], "fav": inf["fav"], "name": inf["name"],
                      "w": inf["w"], "h": inf["h"], "faces": fc.get(a, []),
                      "video": inf.get("type") == "VIDEO", "duration": inf.get("duration") or 0.0}
    return out


# ---------- files ----------
def fetch(asset_id: str, kind: str) -> tuple[bytes, str] | None:
    """kind: thumbnail | preview | original | video (playable MP4 of a video asset)"""
    if not UUID_RE.match(asset_id):
        return None
    if own.is_own(asset_id):
        return own.fetch(asset_id, kind)
    if IMAGES_URL:  # GPU worker: go through the Slidesong app so the Immich API key never leaves its host
        r = _images_client.get(f"{IMAGES_URL}/api/assets/{asset_id}/{kind}",
                               headers={"Authorization": f"Bearer {os.environ.get('WORKER_TOKEN', '')}"})
        return (r.content, r.headers.get("content-type", "")) if r.status_code == 200 else None
    path = {"original": f"/assets/{asset_id}/original", "video": f"/assets/{asset_id}/video/playback"}.get(
        kind, f"/assets/{asset_id}/thumbnail")
    r = _client.get(path, params=None if kind in ("original", "video") else {"size": kind}, timeout=300)
    if r.status_code != 200:
        return None
    return r.content, r.headers.get("content-type", "application/octet-stream")


def video_to_file(asset_id: str, dest) -> bool:
    """Download a video asset's playable MP4 to a local file (streamed, it can be large)."""
    if not UUID_RE.match(asset_id):
        return False
    if IMAGES_URL:
        url, headers, client = (f"{IMAGES_URL}/api/assets/{asset_id}/video",
                                {"Authorization": f"Bearer {os.environ.get('WORKER_TOKEN', '')}"}, _images_client)
    else:
        url, headers, client = (f"/assets/{asset_id}/video/playback", {}, _client)
    with client.stream("GET", url, headers=headers, timeout=600) as r:
        if r.status_code not in (200, 206):
            return False
        with open(dest, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    return True


def video_stream(asset_id: str, range_header: str | None):
    """Proxy a video asset with Range support (for the browser's <video>). Returns an open httpx response."""
    req = _client.build_request("GET", f"/assets/{asset_id}/video/playback",
                                headers={"Range": range_header} if range_header else {}, timeout=300)
    return _client.send(req, stream=True)


# ---------- vectors (optional, read-only access to smart_search) ----------
def vectors(asset_ids):
    if not VEC_DSN or not asset_ids or all(own.is_own(a) for a in asset_ids):
        return None
    try:
        import psycopg
        with psycopg.connect(VEC_DSN, connect_timeout=5) as c, c.cursor() as cur:
            cur.execute('select "assetId"::text, embedding::text from smart_search where "assetId" = any(%s::uuid[])',
                        (list(asset_ids),))
            got = {a: e for a, e in cur.fetchall()}
    except Exception as e:  # no vectors: the app keeps working
        print("vectors unavailable:", e)
        return None
    if not got:
        return None  # none processed yet: their size (the model's) is not known
    dim = len(parse_vec(next(iter(got.values()))))
    emb = np.zeros((len(asset_ids), dim), np.float32)
    for k, a in enumerate(asset_ids):
        if a in got:
            emb[k] = parse_vec(got[a])
    emb /= np.linalg.norm(emb, axis=1, keepdims=True) + 1e-9
    return emb


def parse_vec(s: str) -> np.ndarray:
    return np.array(s.strip("[]").split(","), dtype=np.float32)


_mismatch_said = set()


def same_model(text_vec, dim: int) -> bool:
    """Whether a text embedding can be compared with Immich's stored vectors of `dim` values: they must come from
    the same CLIP model (only a different size can be told apart). Says so in the log once when not."""
    if len(text_vec) == dim:
        return True
    if dim not in _mismatch_said:
        _mismatch_said.add(dim)
        print(f"Immich's photo vectors have {dim} values and the text model asked for ({CLIP_MODEL}) gives "
              f"{len(text_vec)}: photos are not matched with texts. Set IMMICH_CLIP_MODEL to the model of Immich's "
              "Smart Search.")
    return False


# ---------- ML: text embeddings ----------
_emb_cache: dict = {}
_emb_lock = threading.Lock()


class TextModelDown(RuntimeError):
    """Immich's machine learning gave no vector: photos can still be chosen, without comparing them with texts.
    `refused`: it did answer, with an error, for example because it does not know the model."""
    def __init__(self, text: str, refused: bool = False):
        super().__init__(text)
        self.refused = refused


def text_embedding(text: str, lang: str = "spa_Latn") -> np.ndarray:
    key = (text, lang)
    with _emb_lock:
        if key in _emb_cache:
            return _emb_cache[key]
    last = refused = None
    for url in ML_URLS:
        try:
            r = httpx.post(url.rstrip("/") + "/predict", timeout=httpx.Timeout(120, connect=5), files={
                "entries": (None, json.dumps({"clip": {"textual": {"modelName": CLIP_MODEL, "options": {"language": lang}}}})),
                "text": (None, text)})
            r.raise_for_status()
            raw = r.json()["clip"]
            v = parse_vec(raw) if isinstance(raw, str) else np.asarray(raw, dtype=np.float32)
            v /= np.linalg.norm(v) + 1e-9
            with _emb_lock:
                _emb_cache[key] = v
            return v
        except Exception as e:
            last = e
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code not in (502, 503, 504):
                refused = e.response.status_code  # (those three: a proxy in front of one that is off)
    if refused:
        raise TextModelDown(f"Immich ML refused the text model {CLIP_MODEL} (check IMMICH_CLIP_MODEL): error {refused}",
                            refused=True)
    raise TextModelDown(f"Immich ML is not responding: {last}")
