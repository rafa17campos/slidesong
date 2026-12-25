"""Worker for heavy jobs on a machine with an NVIDIA GPU (CUDA + NVENC). Started by hand.

    uvicorn slidesong.worker:app --host 0.0.0.0 --port 8097

Shared by several apps (Slidesong, a photo library service…), each with its own token; one job at a time.
Env: WORKER_TOKEN (Slidesong's), WORKER_TOKENS ("name:token,…", other clients), IMMICH_URL + IMMICH_API_KEY
(read-only: the worker fetches photos and faces itself), else SLIDESONG_IMAGES_URL (photos through Slidesong),
SLIDESONG_VCODEC=h264_nvenc, WHISPER_DEVICE=cuda.
One job at a time. Results are deleted once downloaded (or after 6 h); a job is only seen by the client that started
it, and one that runs longer than limits.job_limit is stopped.
/score and /tag take video_mode: "fast" (default) analyses a video on Immich's preview only, "deep" on frames sampled
from the video too (videoframes.py; docs/analysers.md, "Videos"). WORKER_FRAME_CACHE_MB caps the frames kept between
jobs (2048).
"""
import hmac
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import threading
import time
import traceback
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path

# Windows: CUDA DLLs installed with pip (nvidia-cublas-cu12; cuDNN ships with ctranslate2)
if sys.platform == "win32":
    import site
    for sp in site.getsitepackages():
        for bin_dir in Path(sp, "nvidia").glob("*/bin"):
            os.add_dll_directory(str(bin_dir))
            os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ["PATH"]

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse

from . import analyze, guard, remote, render, videoframes, own
from . import config
from .limits import GRACE, MAX, deep_limit, finite, job_limit, song_limit

TOKEN = config.token("WORKER_TOKEN")  # Slidesong's (it also lets the worker fetch photos through Slidesong)


def _tokens() -> dict[str, str]:
    """Clients and their tokens: WORKER_TOKEN is Slidesong's; WORKER_TOKENS="name:token,name:token" adds others
    (e.g. a photo library service), each revocable on its own."""
    out = {"slidesong": TOKEN} if TOKEN else {}
    for part in os.environ.get("WORKER_TOKENS", "").split(","):
        name, _, tok = part.partition(":")
        if tok.strip().startswith("change-me"):
            print(f"WORKER_TOKENS: the token of {name.strip()} is still the example's: left aside until it is changed")
        elif name.strip() and tok.strip():
            out[name.strip()] = tok.strip()
    return out


TOKENS = _tokens()
# With its own read-only Immich key the worker fetches photos and faces itself, inside the home network: any client
# just sends asset ids. Without it, photos come through Slidesong (SLIDESONG_IMAGES_URL), for Slidesong only.
IMMICH = os.environ.get("IMMICH_URL", "").rstrip("/")
IMMICH_KEY = os.environ.get("IMMICH_API_KEY", "")
WORK = Path(os.environ.get("WORKER_DIR", tempfile.gettempdir())) / "slidesong-worker"
WORK.mkdir(parents=True, exist_ok=True)
FRAMES = WORK / "frames"  # video frames (deep video mode), shared by jobs: a video's tag and score jobs extract once
FRAME_CACHE_BYTES = int(float(os.environ.get("WORKER_FRAME_CACHE_MB") or 2048) * 2 ** 20)
VIDEO_MODES = ("fast", "deep")
JOB_DIR = re.compile(r"[0-9a-f]{16}")  # secrets.token_hex(8): a job's folder in WORK


def _clean_work():
    """Job folders of an earlier run (its jobs are forgotten on restart): renders, songs, inputs. Not the frames."""
    for p in WORK.iterdir():
        if p.is_dir() and JOB_DIR.fullmatch(p.name):
            shutil.rmtree(p, ignore_errors=True)


@asynccontextmanager
async def lifespan(_app):
    _clean_work()
    yield


app = FastAPI(title="Slidesong worker", lifespan=lifespan)
_jobs: dict[str, dict] = {}
_busy = threading.Lock()
SONG_BYTES = 512 * 2 ** 20  # with a job, at most (as api_projects.MAX_SONG)


def auth(authorization: str = Header("")) -> str:
    """The calling client's name."""
    given = authorization.encode()  # bytes: compare_digest refuses str with anything but ASCII
    for name, tok in TOKENS.items():
        if hmac.compare_digest(given, f"Bearer {tok}".encode()):
            return name
    raise HTTPException(401)


class TokenFirst:
    """No token, no reading: the endpoints check it too, but only once the body (a song, images) has been taken in."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] != "/health":
            given = next((v.decode("latin-1") for k, v in scope["headers"] if k.lower() == b"authorization"), "")
            try:
                auth(given)
            except HTTPException:
                return await JSONResponse({"detail": "Unauthorized"}, status_code=401)(scope, receive, send)
        await self.app(scope, receive, send)


app.add_middleware(guard.BodyLimit, files=SONG_BYTES + own.MAX_IMAGES * own.MAX_BYTES)
app.add_middleware(TokenFirst)


def _immich_client():
    import httpx
    return httpx.Client(base_url=IMMICH + "/api", headers={"x-api-key": IMMICH_KEY}, timeout=60,
                        transport=httpx.HTTPTransport(retries=2))  # retries: connection failures only


def _can_fetch(client: str):
    if not (IMMICH and IMMICH_KEY) and not (client == "slidesong" and config.env("IMAGES_URL")):
        raise HTTPException(503, "this worker cannot fetch photos for this client (no IMMICH_URL / IMMICH_API_KEY)")


def _immich_faces(items) -> set[str]:
    """Face boxes (relative), person names and person ids from Immich for the items that came without them. Returns
    the ids Immich gave no faces for (an error, or it did not answer; all of them when the worker has no Immich key
    of its own): those items stay without "faces" (unknown), never with none."""
    import httpx
    from concurrent.futures import ThreadPoolExecutor
    todo = [it for it in items if "faces" not in it]
    if not todo:
        return set()
    if not (IMMICH and IMMICH_KEY):
        return {it["id"] for it in todo}
    failed = set()

    def one(client, it):
        try:
            r = client.get("/faces", params={"id": it["id"]})
            fl = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            fl = None
        if not isinstance(fl, list):
            failed.add(it["id"])
            return
        it["faces"] = [{"box": [f["boundingBoxX1"] / f["imageWidth"], f["boundingBoxY1"] / f["imageHeight"],
                                f["boundingBoxX2"] / f["imageWidth"], f["boundingBoxY2"] / f["imageHeight"]],
                        "name": (f.get("person") or {}).get("name") or "",
                        "person_id": (f.get("person") or {}).get("id")}
                       for f in fl if isinstance(f, dict) and f.get("imageWidth") and f.get("imageHeight")]
    with _immich_client() as client, ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda it: one(client, it), todo))
    return failed


def _forget(jid):
    """Drop an ended job and its folder. The folder of a job given up on whose thread still runs is removed by that
    thread when it ends: it may still be writing there."""
    j = _jobs.pop(jid, None)
    if j is None:
        return
    j["_forget"] = True
    if j["_finished"].is_set():
        shutil.rmtree(WORK / jid, ignore_errors=True)


def _cleanup():
    for jid, j in list(_jobs.items()):
        if time.time() - j["created"] > 6 * 3600 and j["state"] != "running":
            _forget(jid)
    videoframes.clean_cache(FRAMES, max_bytes=FRAME_CACHE_BYTES)


_local = threading.local()  # in a job's thread: the processes it started


def _spawned(proc):
    """A process started by the job of this thread (render.spawned, the analysers): killed if the job hangs."""
    procs = getattr(_local, "procs", None)
    if procs is not None:
        procs.append(proc)


render.spawned = _spawned


def _kill(procs):
    for p in list(procs):
        try:
            if p.poll() is None:
                p.kill()
        except OSError:
            pass


def _stopped(limit):
    return f"stopped after {limit / 60:.0f} min, the most this job may take"


class Cancelled(Exception):
    pass


class TimedOut(Exception):
    pass


KILL_WAIT = 10  # s a job given up on has to end once its processes are killed, before the worker takes others


def _start(kind, fn, client, limit):
    """Run fn(folder, prog) as the worker's one job, in a thread of its own; its id. prog(x) reports progress and
    prog.check() stops the job when it is cancelled or runs past `limit` s; prog.set_limit(s) gives it s from now on
    instead (a deep job once it knows its videos), up to MAX in all. A job stuck where it never reports is
    given up on GRACE s later: marked an error, the processes it started killed (a hung ffmpeg would keep the GPU
    from the next job), and the worker takes other jobs."""
    if not _busy.acquire(blocking=False):
        raise HTTPException(409, "the worker is busy with another job")
    try:
        _cleanup()
        jid = secrets.token_hex(8)
        d = WORK / jid
        d.mkdir()
    except BaseException:
        _busy.release()
        raise
    finished = threading.Event()  # the job's thread is done with its folder
    procs = []
    limit = min(limit, MAX)
    job = {"kind": kind, "client": client, "state": "running", "progress": 0.0, "error": None, "limit": round(limit),
           "created": time.time(), "_finished": finished}
    _jobs[jid] = job
    t0 = time.monotonic()
    deadline = t0 + limit
    released = threading.Lock()  # _busy is let go once: by the job, or by the watchdog when it hangs

    def release():
        if released.acquire(blocking=False):
            _busy.release()

    def check():
        if job.get("cancel"):
            raise Cancelled()
        if time.monotonic() > deadline:
            raise TimedOut(_stopped(limit))

    def set_limit(seconds):
        nonlocal limit, deadline
        limit = min(time.monotonic() - t0 + finite(seconds), MAX)
        deadline = t0 + limit
        job["limit"] = round(limit)  # the client waits as long

    def prog(x):
        check()
        job["progress"] = round(float(x), 3)
    prog.check = check
    prog.set_limit = set_limit

    def end(**state):
        if job["state"] == "running":  # not when the watchdog already gave up on it
            job.update(state)

    def target():
        _local.procs = procs
        try:
            fn(d, prog)
            end(state="done", progress=1.0)
        except Cancelled:
            shutil.rmtree(d, ignore_errors=True)  # nothing of it will be asked for
            end(state="cancelled")
        except Exception as e:
            traceback.print_exc()
            end(state="error", error=str(e))
        finally:
            release()
            finished.set()
            if job.get("_forget"):  # forgotten while it still ran
                shutil.rmtree(d, ignore_errors=True)

    def watchdog():
        while not finished.wait(max(0.0, deadline - time.monotonic()) + GRACE):
            if time.monotonic() < deadline + GRACE:  # its limit was raised meanwhile
                continue
            print(f"job {jid} ({kind}) did not stop {GRACE} s after its limit: given up on, its processes killed, "
                  "the worker takes other jobs", flush=True)
            job["cancel"] = True
            end(state="error", error=_stopped(limit))
            _kill(procs)
            finished.wait(KILL_WAIT)  # without them it usually ends right away
            release()
            return

    try:
        job["_thread"] = threading.Thread(target=target, daemon=True)
        job["_thread"].start()
        threading.Thread(target=watchdog, daemon=True).start()
    except BaseException:
        _jobs.pop(jid, None)
        shutil.rmtree(d, ignore_errors=True)
        release()
        raise
    return jid


def _own_job(jid, client):
    """The job, if it is this client's (another client's is as unknown as one that does not exist)."""
    j = _jobs.get(jid)
    if not j or j.get("client") != client:
        raise HTTPException(404)
    return j


@app.get("/health")
def health(nonce: str = ""):
    """What this worker can do. It needs no token; `nonce` has it prove that it has the client's (remote.health)."""
    import shutil as sh
    sc, tg = analyser(SCORER_DIR), analyser(TAGGER_DIR)
    proofs = [remote.proof(t, nonce) for t in TOKENS.values()] if re.fullmatch(r"[0-9a-f]{32}", nonce) else []
    return {"ok": True, "proofs": proofs, "busy": _busy.locked(), "scorer": bool(_scorer_python()),
            "tagger": bool(_venv_python(TAGGER_DIR)),
            "vcodec": config.env("VCODEC", "libx264"),
            "whisper": os.environ.get("WHISPER_DEVICE", "cpu"), "ffmpeg": bool(sh.which("ffmpeg")),
            # video_mode=deep can be honoured (with analysers whose manifest says local_images)
            "video_modes": list(VIDEO_MODES),
            "own_images": True,  # takes the project's own images with a render
            # its own Immich key: it looks up the faces of photos sent without them (else it leaves those out)
            "own_immich": bool(IMMICH and IMMICH_KEY),
            "video_deep": bool(IMMICH and IMMICH_KEY and sh.which("ffmpeg") and sh.which("ffprobe")),
            # which analysers these are (docs/analysers.md): clients keep each record with its scorer's identity
            "scorer_version": sc.get("version"), "scorer_name": sc.get("name"), "scorer_info": sc,
            "tagger_model": tg.get("name"), "tagger_info": tg}


def analyser(folder) -> dict:
    """An analyser's manifest (analyser.json: kind, name, version, script, and for a scorer its face_focus
    thresholds). Older folders without one: the scorer's VERSION read from score.py."""
    try:
        m = json.loads((Path(folder) / "analyser.json").read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        pass
    try:
        v = re.search(r"^VERSION = (\d+)", (Path(folder) / "score.py").read_text(encoding="utf-8"), re.M)
        # the reference scorer before it had a manifest
        return {"kind": "scorer", "name": "aesthetic-v2.5", "version": int(v.group(1)), "script": "score.py",
                "face_focus": {"blurry": 1.6, "soft": 1.8}} if v else {}
    except OSError:
        return {}


def _song_ext(song):
    """The song's extension, for the file it is written to here: the client's name is not trusted with more."""
    ext = Path(song.filename or "").suffix.lower()
    return ext if re.fullmatch(r"\.[a-z0-9]{1,5}", ext) else ".mp3"


async def _read_images(images):
    """The project's own images sent with a job: {file name: bytes}, only names that are their ids."""
    return {f.filename: await f.read() for f in images
            if re.fullmatch(own.PREFIX + r"[0-9a-f-]{27}\.jpg", f.filename or "")}


def _keep_images(d, sent):
    """Write the images sent into the job's folder; they are looked up there while the result is used."""
    if not sent:
        return nullcontext()
    (d / "images").mkdir()
    for name, data in sent.items():
        (d / "images" / name).write_bytes(data)
    return own.root(d / "images")


@app.post("/render")
async def post_render(project: str = Form(...), quality: str = Form("preview"), song: UploadFile = File(...),
                      images: list[UploadFile] = File([]), client: str = Depends(auth)):
    p = json.loads(project)
    size = render.SIZES.get(quality, render.SIZES["preview"])
    data = await song.read()
    sent = await _read_images(images)
    ext = _song_ext(song)

    def fn(d, prog):
        (d / f"song{ext}").write_bytes(data)
        with _keep_images(d, sent):
            render.render(p, p["assets"], d / f"song{ext}", d / "out.mp4", size, prog,
                          use_original=quality.startswith("final"),
                          fps=render.FINAL_FPS if quality.startswith("final") else render.FPS)

    return {"id": _start("render", fn, client, song_limit("render", p))}


@app.post("/clips")
async def post_clips(project: str = Form(...), images: list[UploadFile] = File([]), client: str = Depends(auth)):
    """One video file per shot (for editing in another app), returned as a zip with clips.json."""
    p = json.loads(project)
    sent = await _read_images(images)

    def fn(d, prog):
        import zipfile
        with _keep_images(d, sent):
            info = render.render_clips(p, p["assets"], d / "clips", (1920, 1080), prog, use_original=True)
        with zipfile.ZipFile(d / "clips.zip", "w", zipfile.ZIP_STORED) as z:
            z.writestr("clips.json", json.dumps(info))
            for c in info:
                z.write(d / "clips" / c["file"], c["file"])

    return {"id": _start("clips", fn, client, song_limit("clips", p))}


@app.post("/transcribe")
async def post_transcribe(lines: str = Form(...), song: UploadFile = File(...), language: str = Form(""),
                          client: str = Depends(auth)):
    lyrics = json.loads(lines)
    data = await song.read()
    ext = _song_ext(song)

    def fn(d, prog):
        (d / f"song{ext}").write_bytes(data)
        words = analyze.transcribe(d / f"song{ext}", lyrics, prog, language or None)
        (d / "words.json").write_text(json.dumps(words, ensure_ascii=False))

    # what the file would last at 64 kbit/s: longer than the song really does (as the client reckons it)
    return {"id": _start("transcribe", fn, client, job_limit("transcribe", seconds=len(data) / 8000))}


SCORER_DIR = Path(os.environ.get("SCORER_DIR", Path(__file__).resolve().parent.parent / "scorer"))


TAGGER_DIR = Path(os.environ.get("TAGGER_DIR", Path(__file__).resolve().parent.parent / "tagger"))


def _venv_python(folder):
    for cand in (folder / ".venv" / "Scripts" / "python.exe", folder / ".venv" / "bin" / "python"):
        if cand.exists():
            return str(cand)
    return None


def _scorer_python():
    return _venv_python(SCORER_DIR)


SECRET_ENV = ("WORKER_TOKEN", "WORKER_TOKENS", "IMMICH_API_KEY")


def _script_source(manifest=None):
    """(where the analyser fetches photos, for input.json; its environment). The key or token goes in the
    environment (ANALYSER_IMMICH_KEY / ANALYSER_TOKEN); the worker's other secrets not at all. An analyser whose
    manifest does not say "credentials": "env" (an older or another one, which may read immich_key / token from
    input.json) also gets it in input.json, for this release only (deprecated: docs/analysers.md)."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in SECRET_ENV and not k.upper().startswith("ANALYSER_")}
    env["PYTHONUTF8"] = "1"
    if IMMICH and IMMICH_KEY:
        source, secret, legacy = {"immich_url": IMMICH}, {"ANALYSER_IMMICH_KEY": IMMICH_KEY}, {"immich_key": IMMICH_KEY}
    else:
        source, secret, legacy = ({"images_url": config.env("IMAGES_URL", "")}, {"ANALYSER_TOKEN": TOKEN},
                                  {"token": TOKEN})
    if (manifest or {}).get("credentials") != "env":
        source.update(legacy)
    return source, {**env, **secret}


def _write_private(path, text):
    """A file only the worker's user can read (input.json may hold a key)."""
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(text)


def _run_script(folder, script, data, d, prog, result_name, fold=None):
    """Run `script` from `folder`'s venv on `data` (list of items), reporting progress by output lines. `fold` turns
    the output lines into the result's records (the frames of a video into one record)."""
    import subprocess
    py = _venv_python(folder)
    inp, out = d / "in.json", d / "out.jsonl"
    m = analyser(folder)
    source, env = _script_source(m)
    if m.get("credentials") != "env":
        print(f"warning: the analyser in {folder} does not say \"credentials\": \"env\" in analyser.json: its "
              "Immich key or token also goes in its input file, for this release only (docs/analysers.md)", flush=True)
    _write_private(inp, json.dumps({**source, "items": data}, ensure_ascii=False))
    err = d / "stderr.log"  # a file, not a pipe: MediaPipe logs a lot and a full pipe would stall the script
    try:
        with open(err, "wb") as ef:
            proc = subprocess.Popen([py, "-X", "utf8", str(folder / script), str(inp), str(out)], cwd=str(folder),
                                    env=env, stdout=subprocess.DEVNULL, stderr=ef)
        _spawned(proc)
        while proc.poll() is None:
            time.sleep(1.0)
            try:
                prog.check()
                if out.exists():
                    prog(sum(1 for _ in open(out, encoding="utf-8")) / max(1, len(data)))
            except BaseException:  # cancelled, or past its time: the GPU is freed right away
                proc.kill()
                proc.wait()
                raise
    finally:
        inp.unlink(missing_ok=True)  # it may hold a key: not left behind
    log = err.read_text(encoding="utf-8", errors="replace")
    for line in log.splitlines():
        if line.startswith("warning: "):
            print(f"{script}: {line}", flush=True)
    if proc.returncode != 0:
        raise RuntimeError(f"{script} failed: " + log[-400:])
    recs = [json.loads(l) for l in open(out, encoding="utf-8") if l.strip()]
    if data and not recs:  # every photo unreadable: Immich down, or an analyser that found no key where it looked
        print(f"warning: {script} gave no record for any of {len(data)} items; see its log above "
              "(docs/analysers.md, credentials)", flush=True)
    (d / result_name).write_text(json.dumps(fold(recs) if fold else recs), encoding="utf-8")


PLAIN_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def _items(text: str) -> list[dict]:
    """The photos a client asks about. An id goes into Immich's addresses and into file names here, so only plain
    ones; `image` (a local file the analyser reads) is the worker's own to set, never a client's."""
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if not (isinstance(data, list) and all(isinstance(it, dict) and isinstance(it.get("id"), str)
                                           and PLAIN_ID.fullmatch(it["id"]) for it in data)):
        raise HTTPException(400, "items is a list of {id, …} with Immich asset ids")
    return [{k: v for k, v in it.items() if k != "image"} for it in data]


def _video_mode(v):
    v = (v or "").strip() or "fast"
    if v not in VIDEO_MODES:
        raise HTTPException(400, "video_mode is fast or deep")
    return v


def _part(prog, a, b):
    """`prog` for one part of a job, from a to b of the whole."""
    def p(x):
        prog(a + (b - a) * x)
    p.check = prog.check
    p.set_limit = getattr(prog, "set_limit", None)
    return p


def _deep_ready(manifest):
    """Whether videos can be analysed deep with this analyser; why not in the worker's log."""
    why = None
    if not (IMMICH and IMMICH_KEY):
        why = "the worker has no Immich key of its own (IMMICH_URL + IMMICH_API_KEY)"
    elif not manifest.get("local_images"):
        why = f"the analyser {manifest.get('name') or '?'} does not read local images (local_images in analyser.json)"
    elif not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        why = "ffmpeg or ffprobe is not on the PATH"
    if why:
        print(f"video_mode=deep: {why}; videos are analysed on their preview (fast)", flush=True)
    return not why


def _immich_assets(ids):
    """{asset id: Immich's asset (type, duration, checksum…) or None when it cannot be had}; the failures (HTTP
    status or error) in the worker's log, once per job."""
    import httpx
    from concurrent.futures import ThreadPoolExecutor
    failed = {}

    def one(client, i):
        try:
            r = client.get(f"/assets/{i}")
            if r.status_code == 200:
                return i, r.json()
            why = f"HTTP {r.status_code}"
        except (httpx.HTTPError, ValueError) as e:
            why = type(e).__name__
        failed[why] = failed.get(why, 0) + 1
        return i, None
    with _immich_client() as client, ThreadPoolExecutor(8) as pool:
        out = dict(pool.map(lambda i: one(client, i), ids))
    if failed:
        print(f"video_mode=deep: Immich did not describe {sum(failed.values())} of {len(ids)} assets "
              f"({', '.join(f'{k}: {n}' for k, n in failed.items())}); they are analysed as fast. The worker's "
              "Immich key needs asset.read.", flush=True)
    return out


def _video_frames(data, prog):
    """(asset ids of the videos analysed deep, {asset id: [(seconds, frame file)]}). Items that say they are
    photos ("type": "IMAGE", as Immich names it) are not looked up."""
    assets = _immich_assets([it["id"] for it in data if str(it.get("type", "")).upper() != "IMAGE"])
    videos = [(i, a) for i, a in assets.items() if isinstance(a, dict) and a.get("type") == "VIDEO"]
    times = {i: videoframes.sample_times(videoframes.parse_duration(a.get("duration"))) for i, a in videos}
    if getattr(prog, "set_limit", None):  # the job's time by its videos' length, now that it is known
        prog.set_limit(deep_limit(len(data), [len(t) for t in times.values()]))
    ex = videoframes.Extractor(IMMICH, IMMICH_KEY, FRAMES, prog.check, lambda m: print(m, flush=True))
    frames = {}
    try:
        for k, (i, a) in enumerate(videos):
            if times[i]:  # else too short for a frame of its own: its preview only
                frames[i] = ex.frames(i, a.get("checksum") or "", times[i])
                if i in ex.unreadable:
                    print(f"warning: video {i}: ffmpeg could not read it, analysed on its preview only", flush=True)
                elif i in ex.empty:
                    print(f"warning: video {i}: no frame at the sampled times (its stream is shorter than Immich "
                          "says), analysed on its preview only", flush=True)
            prog((k + 1) / len(videos))
    finally:
        ex.close()
        videoframes.clean_cache(FRAMES, keep=ex.used, max_bytes=FRAME_CACHE_BYTES)
    return {i for i, _ in videos}, frames


def _analyse(folder, kind, default_script, data, d, prog, video_mode):
    """Run an analyser on `data`; with video_mode deep, each video is expanded into frames first and folded back
    into one record after."""
    m = analyser(folder)
    videos, frames, fold = set(), {}, None
    if video_mode == "deep" and _deep_ready(m):
        videos, frames = _video_frames(data, _part(prog, 0, 0.3))
        if videos:
            prog = _part(prog, 0.3, 1)
            fold = lambda recs: videoframes.fold(recs, videos, kind)  # noqa: E731
    _run_script(folder, m.get("script", default_script), videoframes.expand(data, frames), d, prog, "result.json",
                fold)


@app.post("/score")
async def post_score(items: str = Form(...), video_mode: str = Form(""), client: str = Depends(auth)):
    """Quality scores for a list of photos ({id, faces?}) with scorer/score.py in its own venv. Faces left out
    are looked up in Immich when the worker has its own key; without it, such photos are left out of the job.
    video_mode: fast (default) or deep."""
    py = _scorer_python()
    if not py:
        raise HTTPException(503, "scorer not installed on this worker")
    mode = _video_mode(video_mode)
    _can_fetch(client)
    data = _items(items)

    def fn(d, prog):
        unknown = _immich_faces(data)
        if unknown:  # a record would say they have no faces: left out, the client asks for them again
            why = "Immich gave none" if IMMICH and IMMICH_KEY else "the worker has no Immich key of its own"
            print(f"faces not known for {len(unknown)} of {len(data)} photos ({why}): left out of this job",
                  flush=True)
        todo = [it for it in data if it["id"] not in unknown]
        if todo:
            _analyse(SCORER_DIR, "score", "score.py", todo, d, prog, mode)
        else:
            (d / "result.json").write_text("[]", encoding="utf-8")

    return {"id": _start("score", fn, client, job_limit("score", len(data), deep=mode == "deep"))}


@app.post("/tag")
async def post_tag(items: str = Form(...), video_mode: str = Form(""), client: str = Depends(auth)):
    """Object/scene tags (RAM++) for a list of photos ({id}) with tagger/tag.py in its own venv. video_mode: fast
    (default) or deep."""
    if not _venv_python(TAGGER_DIR):
        raise HTTPException(503, "tagger not installed on this worker")
    mode = _video_mode(video_mode)
    _can_fetch(client)
    data = _items(items)

    def fn(d, prog):
        _analyse(TAGGER_DIR, "tag", "tag.py", data, d, prog, mode)

    return {"id": _start("tag", fn, client, job_limit("tag", len(data), deep=mode == "deep"))}


@app.get("/jobs/{jid}")
def job(jid: str, client: str = Depends(auth)):
    return {k: v for k, v in _own_job(jid, client).items() if k not in ("created", "client") and k[0] != "_"}


@app.get("/jobs/{jid}/result")
def result(jid: str, client: str = Depends(auth)):
    j = _own_job(jid, client)
    if j["state"] != "done":
        raise HTTPException(404)
    f = WORK / jid / {"render": "out.mp4", "transcribe": "words.json", "score": "result.json",
                      "tag": "result.json", "clips": "clips.zip"}[j["kind"]]
    return FileResponse(f)


@app.post("/jobs/{jid}/cancel")
def cancel(jid: str, client: str = Depends(auth)):
    j = _own_job(jid, client)  # unknown (e.g. the worker restarted): the client queues the batch again
    if j["state"] == "running":
        j["cancel"] = True
    return {"ok": True}


@app.delete("/jobs/{jid}")
def delete(jid: str, client: str = Depends(auth)):
    """Forget a job that has ended, and its files (a cancelled one leaves none once it stops)."""
    if _own_job(jid, client)["state"] != "running":
        _forget(jid)
    return {"ok": True}
