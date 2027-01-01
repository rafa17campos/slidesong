"""Client for the GPU worker. If it does not answer, the app does the work locally."""
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path

import httpx
from . import config
from .limits import JOB_BASE, WAIT_SLACK, finite, job_limit, song_limit

URL = config.env("WORKER_URL", "").rstrip("/")
TOKEN = config.token("WORKER_TOKEN")
NAME = config.env("WORKER_NAME", "GPU computer")


class WorkerGone(Exception):
    pass


class WorkerTaken(WorkerGone):
    """It is there, but with another job: it can be asked again later."""


class JobFailed(RuntimeError):
    """The worker ran the job and it ended in an error."""


def _detail(r):
    """The worker's refusal, as its message (FastAPI's {"detail": ...}) or the start of the body."""
    try:
        d = r.json().get("detail")
        if isinstance(d, str):
            return d
    except Exception:
        pass
    return r.text[:200]


class Cancelled(Exception):
    """The user cancelled the job (raised from progress callbacks)."""


def configured() -> bool:
    return bool(URL and TOKEN)


def warn_if_half_configured():
    if bool(URL) != bool(TOKEN):
        print(f"GPU worker left aside: it needs both SLIDESONG_WORKER_URL and WORKER_TOKEN, and only "
              f"{'SLIDESONG_WORKER_URL' if URL else 'WORKER_TOKEN'} is set")


def proof(token: str, nonce: str) -> str:
    """What only somebody with the token can answer to `nonce`, without saying the token."""
    return hmac.new(token.encode(), f"slidesong-worker:{nonce}".encode(), hashlib.sha256).hexdigest()


_unproven = False  # said once, not at every look
analyses: bool | None = None  # can_analyse, as the worker last said (None: it has not answered yet)


def can_analyse(health: dict | None) -> bool:
    """Whether a worker that says this gives photos all their analysis: only photos with scores get their tags."""
    return bool(health and health.get("scorer") and health.get("tagger"))


def health() -> dict | None:
    """The worker's /health (with `busy`), or None when it does not answer or does not prove that it has the token:
    the GPU machine is often off, and whoever had its address meanwhile would be sent the token, songs and photos."""
    global _unproven, analyses
    if not configured():
        return None
    nonce = secrets.token_hex(16)
    try:
        r = httpx.get(URL + "/health", params={"nonce": nonce}, timeout=1.5)
        h = r.json() if r.status_code == 200 else None
        if not isinstance(h, dict):
            return None
        given = h.pop("proofs", None) or []
        want = proof(TOKEN, nonce)
        if any(isinstance(p, str) and hmac.compare_digest(p.encode(), want.encode()) for p in given):
            _unproven, analyses = False, can_analyse(h)
            return h
    except Exception:
        return None
    if not _unproven:
        _unproven = True
        print(f"{NAME} left aside: it does not prove that it has WORKER_TOKEN. Update the worker's files to this "
              "version of Slidesong and check that both have the same token")
    return None


def available() -> dict | None:
    """The worker if it is on and free right now (for background work, which can wait for later)."""
    h = health()
    return h if h and not h.get("busy") else None


def wait_free(progress=None, max_wait=900) -> dict | None:
    """For a job the user started: the worker if it is on, waiting while it is busy (usually with the background
    photo analysis, which works in short chunks) instead of quietly running it here, much slower.
    None if it is off (or still busy after `max_wait` s). The wait shows up in the job bar and can be cancelled."""
    t0 = time.time()
    while True:
        h = health()
        if not h:
            return None
        if not h.get("busy"):
            return h
        if time.time() - t0 > max_wait:
            return None
        if progress is not None:
            if hasattr(progress, "where"):
                progress.where(NAME, True, waiting=True)
            if hasattr(progress, "check"):
                progress.check()
        time.sleep(3)


def _h():
    return {"Authorization": f"Bearer {TOKEN}"}


MAX_JSON = 64 * 2 ** 20  # a result kept in memory (words, scores, tags)
MAX_MISSES = 20  # answers in a row that are not the job (network errors, 5xx, a proxy's page) before giving up


def _poll(jid):
    """(the job, None) or (None, why it is not): WorkerGone when the worker no longer knows the job (it restarted:
    404) or this client (the token changed: 401), or refuses it otherwise (another 4xx: the job is cancelled
    first, it may still be running)."""
    try:
        r = httpx.get(f"{URL}/jobs/{jid}", headers=_h(), timeout=10)
    except httpx.HTTPError:
        return None, f"{NAME} stopped responding"
    if 400 <= r.status_code < 500 and r.status_code not in (408, 429):
        if r.status_code not in (401, 404):
            _cancel(jid)
        raise WorkerGone(f"{NAME} lost the job: {_detail(r)}")
    if r.status_code != 200:  # 5xx, 408, 429: a proxy in between, or the worker for a moment
        return None, f"{NAME} lost the job: {_detail(r)}"
    try:
        j = r.json()
        if isinstance(j, dict) and isinstance(j["state"], str):
            return j, None
    except (ValueError, KeyError):
        pass
    return None, f"{NAME} answered something that is not a job: {r.text[:200]}"


def _wait(jid, progress, out_path=None, limit=None):
    """The job's result once it is done; the job is deleted on the worker however it ends. WorkerGone when the
    worker stops answering (MAX_MISSES times in a row), no longer knows the job, or the job runs WAIT_SLACK s past
    `limit` (or past the limit the worker gives it, when longer: a deep job, by its videos' length); a job given up
    on while the worker may still run it is cancelled first."""
    misses = 0
    t0 = time.monotonic()
    end = t0 + (limit or JOB_BASE) + WAIT_SLACK
    try:
        while True:
            time.sleep(1.0)
            if time.monotonic() > end:
                _cancel(jid)
                raise WorkerGone(f"{NAME} took too long")
            j, why = _poll(jid)
            if j is None:
                misses += 1
                if misses > MAX_MISSES:
                    _cancel(jid)
                    raise WorkerGone(why)
                continue
            misses = 0
            if "limit" in j:
                end = max(end, t0 + finite(j["limit"]) + WAIT_SLACK)
            state = j["state"]
            if progress:
                try:
                    progress(j.get("progress", 0))
                except Cancelled:  # stop the worker too, then give up
                    _cancel(jid)
                    raise
            if state == "cancelled":
                raise Cancelled()
            if state == "error":
                raise JobFailed(f"{NAME}: {j.get('error')}")
            if state == "done":
                break
        try:
            with httpx.stream("GET", f"{URL}/jobs/{jid}/result", headers=_h(), timeout=600) as r:
                r.raise_for_status()
                if out_path:
                    tmp = Path(str(out_path) + ".dl")
                    with open(tmp, "wb") as f:
                        for chunk in r.iter_bytes(1 << 20):
                            f.write(chunk)
                    tmp.replace(out_path)
                    return out_path
                got = bytearray()
                for chunk in r.iter_bytes(1 << 20):
                    got += chunk
                    if len(got) > MAX_JSON:
                        raise WorkerGone(f"{NAME} gave a result that is too big")
                return json.loads(got)
        except httpx.HTTPError as e:
            raise WorkerGone(f"{NAME} did not give the result: {type(e).__name__}")
    finally:  # done, failed, cancelled or given up: nothing of it is wanted on the worker any more
        try:
            httpx.delete(f"{URL}/jobs/{jid}", headers=_h(), timeout=10)
        except httpx.HTTPError:
            pass


def _cancel(jid):
    try:
        httpx.post(f"{URL}/jobs/{jid}/cancel", headers=_h(), timeout=10)
    except httpx.HTTPError:
        pass


def _post(path, **kw) -> str:
    """Start a job on the worker: its id. WorkerGone when the worker does not take it."""
    try:
        r = httpx.post(URL + path, headers=_h(), timeout=120, **kw)
    except httpx.HTTPError as e:
        raise WorkerGone(f"{NAME} did not answer: {type(e).__name__}")
    if r.status_code == 200:
        try:
            return r.json()["id"]
        except (ValueError, KeyError, TypeError):
            pass
    raise (WorkerTaken if r.status_code == 409 else WorkerGone)(f"{NAME} refused the job: {_detail(r)}")


def _images(paths):
    """The project's own images, sent along with the job (the worker cannot fetch them from Immich)."""
    return [("images", (p.name, p.read_bytes(), "image/jpeg")) for p in paths]


def render(project, song_path, out_path, quality, progress=None, images=()):
    with open(song_path, "rb") as f:
        jid = _post("/render", data={"project": json.dumps(project, ensure_ascii=False, default=str),
                                     "quality": quality},
                    files=[("song", (Path(song_path).name, f)), *_images(images)])
    return _wait(jid, progress, out_path, song_limit("render", project))


def clips(project, out_path, progress=None, images=()):
    """Per-shot clips (zip with clips.json) rendered on the worker."""
    jid = _post("/clips", data={"project": json.dumps(project, ensure_ascii=False, default=str)},
                files=_images(images) or None)
    return _wait(jid, progress, out_path, song_limit("clips", project))


def transcribe(song_path, lines, progress=None, language=None):
    with open(song_path, "rb") as f:
        jid = _post("/transcribe", data={"lines": json.dumps(lines, ensure_ascii=False), "language": language or ""},
                    files={"song": (Path(song_path).name, f)})
    # the song's length is not known here: what the file would last at 64 kbit/s, longer than it really does
    return _wait(jid, progress, limit=job_limit("transcribe", seconds=Path(song_path).stat().st_size / 8000))


def score(items, progress=None):
    """Quality scores for [{id, faces}] on the worker. Returns a list of score records."""
    jid = _post("/score", data={"items": json.dumps(items, ensure_ascii=False)})
    return _wait(jid, progress, limit=job_limit("score", len(items)))


def tag(items, progress=None):
    """RAM++ tags for [{id}] on the worker. Returns [{id, tags}]."""
    jid = _post("/tag", data={"items": json.dumps(items)})
    return _wait(jid, progress, limit=job_limit("tag", len(items)))
