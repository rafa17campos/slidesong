"""Long work in the background, one job per project: analysing the song, suggesting photos (and analysing
the project's photos on the GPU first), rendering, exporting; refitting what was learned."""
import json
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from fastapi import HTTPException

from . import analyze, clock, export, history, i18n, insights, immich, learn, lyrics_llm, own, remote, render, scores, suggest
from . import config
from .i18n import tr
from . import media, planning, store


LOCAL_NAME = config.env("LOCAL_NAME", "this server")  # shown in the UI when a job runs here


def run_job(pid, name, fn):
    # under the project's lock too: a check made under it (deleting, a new song) holds until it is done
    with store.lock(pid), store.glock:
        if pid in store.running:
            raise HTTPException(409, tr("A job is already running: {job}", job=i18n.JOB_NAME.get(store.running[pid], store.running[pid])))
        store.running[pid] = name

    def set_job(**kw):
        def f(p):
            p.setdefault("jobs", {}).setdefault(name, {}).update(kw)
        store.update(pid, f)

    last = [0.0]
    stop = store.cancels[pid] = threading.Event()

    def progress(x):
        if stop.is_set():  # every long step reports progress: that is where a cancel takes effect
            raise remote.Cancelled()
        if time.time() - last[0] > 1.0:
            last[0] = time.time()
            set_job(progress=round(float(x), 3))

    # where it runs: a machine name, on the GPU worker or here, and whether it is waiting for that worker
    progress.where = lambda w, remote=False, waiting=False: set_job(where=w, remote=remote, waiting=waiting)

    def check(_=None):
        if stop.is_set():
            raise remote.Cancelled()
    progress.check = check
    warnings = []

    def warn(text):  # it ends well, but the user should know this
        if text not in warnings:
            warnings.append(text)
            set_job(warnings=warnings)
    progress.warn = warn

    def ended(**kw):
        try:
            set_job(**kw)
        except Exception as e:  # the project went away (deleted): nothing to tell
            print("job state not saved:", e)

    def target():
        try:  # whatever fails, even the first write, the project is free again afterwards
            set_job(state="running", progress=0, error=None, warnings=[], where=None, remote=None, waiting=False,
                    started=clock.now())
            fn(progress)
            if stop.is_set():
                raise remote.Cancelled()
            set_job(state="done", progress=1, finished=clock.now())
        except remote.Cancelled:
            ended(state="cancelled", error=None, finished=clock.now())
        except Exception as e:
            traceback.print_exc()
            ended(state="error", error=str(e))
        finally:
            with store.glock:
                store.running.pop(pid, None)
                store.cancels.pop(pid, None)

    i18n.thread(target, daemon=True).start()


def job_analyze(pid):
    def fn(progress):
        p = store.load(pid)
        song = store.PROJECTS / pid / p["song"]["file"]
        lines = analyze.clean_lyrics(p.get("lyrics", ""))
        lang = suggest.lyrics_language(p)  # None: Whisper detects it
        dur = analyze.duration(song)
        tempo, bt = analyze.beats(song)
        progress(0.1)
        words = []
        if lines:
            words = None
            sub = lambda x: progress(0.1 + 0.85 * x)
            if remote.wait_free(progress):
                progress.where(remote.NAME, True)
                try:
                    words = remote.transcribe(song, lines, sub, lang)
                except remote.WorkerGone:
                    words = None
            if words is None:
                progress.where(LOCAL_NAME, False)
                words = analyze.transcribe(song, lines, sub, lang)
        al = analyze.align(lines, words, dur) if lines else []

        feats = analyze.audio_features(song, bt)
        for line, sec in zip(al, analyze.lyric_sections(p.get("lyrics", ""))):
            line["section"] = sec
        if p.get("source") != "own":  # what a photo of each line would show: only to choose among photos
            for line, ai in zip(al, lyrics_llm.annotate([l["text"] for l in al], p.get("title", ""),
                                                        p.get("people") or [], lang)):
                line["ai"] = ai

        def f(p):
            planning.set_lines(p, al)  # first: the videos made are compared with the song as it was
            p["song"].update(duration=dur, tempo=tempo, beats=bt, words=words, features=feats)
            new = analyze.plan_slots(dur, bt, al, p.get("pace", "normal"))
            # keep the photos (and pins) already chosen, with their choices, also those of before a new MP3
            planning.reslot(p, p.get("slots") or p.get("slots_kept") or [], new)
            p.pop("slots_kept", None)
        with store.lock(pid):
            store.update(pid, f)
            history.clear(store.PROJECTS / pid)  # older shots do not fit the new analysis
    return fn


SCORE_LIMIT = int(config.env("SCORE_LIMIT", "3000"))  # max new photos scored per suggestion


def score_missing(asset_ids, progress=None, insist=False):
    """Compute and store GPU quality scores for the given photos that do not have them yet (best first). If the worker
    is not free, they are left as they are; with `insist`, WorkerTaken, for who can wait."""
    if insights.pull(asset_ids) == 0:  # another app keeps them and has them all
        return 0
    w = remote.available() or {}
    if insist and not w:
        raise remote.WorkerTaken(f"{remote.NAME} is not free")
    scores.use_scorer(w.get("scorer_info"))  # a different scorer on the worker: its photos get scored again
    todo = scores.missing(asset_ids)[:SCORE_LIMIT]
    if not todo or not w.get("scorer"):
        tag_missing(asset_ids, progress, insist)
        return 0
    immich.faces(todo)  # fills the face cache; a photo Immich did not answer for goes without "faces" so
    # the worker looks them up itself (with "faces": [] the record would claim the photo has none)
    items = [{"id": a, **({"faces": [{"box": f["box"], "name": f.get("person") or "", "person_id": f.get("person_id")}
                                     for f in immich._faces_cache[a]]} if a in immich._faces_cache else {})}
             for a in todo]
    if not w.get("own_immich"):  # it cannot look them up (or is too old to say): asked again next time
        items = [it for it in items if "faces" in it]
    done = 0
    for k in range(0, len(items), 500):
        chunk = items[k:k + 500]
        try:
            recs = remote.score(chunk, lambda x: progress and progress((k + x * len(chunk)) / len(items)))
        except (remote.WorkerGone, remote.JobFailed) as e:  # the suggestion goes on without these scores
            if insist and isinstance(e, remote.WorkerTaken):
                raise
            print("scorer:", e)
            break
        # a record of a photo whose faces were not known would say it has none, and be kept for good
        sent = {it["id"] for it in chunk if "faces" in it}
        recs = [r for r in recs if isinstance(r, dict) and ("faces" in r or r.get("id") in sent)]
        scores.put(recs)
        done += len(recs)
    tag_missing(asset_ids, progress, insist)
    return done


def tag_missing(asset_ids, progress=None, insist=False):
    """RAM++ tags for scored photos that do not have them yet (best first); `insist` as in score_missing."""
    todo = scores.untagged(asset_ids)[:SCORE_LIMIT]
    if not todo:
        return 0
    w = remote.available()
    if insist and not w:
        raise remote.WorkerTaken(f"{remote.NAME} is not free")
    if not (w or {}).get("tagger"):
        return 0
    for k in range(0, len(todo), 500):
        chunk = [{"id": a} for a in todo[k:k + 500]]
        try:
            scores.add_tags(remote.tag(chunk, lambda x: progress and progress((k + x * len(chunk)) / len(todo))))
        except (remote.WorkerGone, remote.JobFailed) as e:
            if insist and isinstance(e, remote.WorkerTaken):
                raise
            print("tagger:", e)
            break
    return len(todo)


POOL_KEYS = ("people", "date_from", "date_to", "album_id", "videos")
SUGGEST_KEYS = POOL_KEYS + ("theme", "order", "flex_days", "learned", "shirtless", "avoid", "tuning", "lyrics_lang")
# pid -> {"state", "total", "done", "error", "waiting", "until" (a busy worker is waited for until then), "pool" (the
# filters being analysed), "again"} (in memory; the results live in scores.sqlite)
prep = {}
prep_lock = threading.Lock()
BUSY_WAIT = 600  # s a busy worker is waited for, in all; what it spends on these photos does not count
_now = time.monotonic
STAYED_BUSY = "the GPU worker is busy"  # prep's error when it gave up waiting


def pool_ids(p):
    """Every photo/video the project's filters select (not only one per burst), minus the excluded ones."""
    if p.get("source") == "own":
        return []
    if not (p.get("people") or p.get("date_from") or p.get("date_to") or p.get("album_id")):
        return []  # no filter yet: that would be the whole library
    ids, _, _, _ = immich.candidates(p.get("people") or [], p.get("date_from"), p.get("date_to"),
                                     videos=(p.get("videos") or "some") != "off")
    album = [a for a in immich.album_assets(p["album_id"])] if p.get("album_id") else []
    excluded = set(p.get("excluded", []))
    return [a for a in dict.fromkeys(list(ids) + album) if a not in excluded]


def _analyzed(ids):
    have = scores.get(ids)
    return sum(1 for a in ids if "tags" in (have.get(a) or {}))


def prepare_pool(pid):
    """Quality scores + RAM++ tags for the whole pool, in chunks; waits while the worker is busy (st["waiting"]; until
    st["until"]), not for one that is off or cannot analyse photos. With another app keeping them (insights.py), from there
    first; what it lacks, with this app's own worker."""
    st = prep[pid]
    with prep_lock:  # start_prepare compares it with the filters there are when it is asked again
        p = store.load(pid)
        st["pool"] = _filters(p)
    ids = pool_ids(p)
    st.update(total=len(ids), done=_analyzed(ids), error=None)
    if insights.configured():  # what the other app has; the rest the usual way, right away
        if insights.pull(ids) == 0:
            st["done"] = _analyzed(ids)
            return
        st["done"] = _analyzed(ids)
    k, missed, failed = 0, False, 0
    while k < len(ids):
        chunk = ids[k:k + 500]
        have = scores.get(chunk)
        tagged = sum(1 for a in chunk if "tags" in (have.get(a) or {}))
        if tagged == len(chunk) or failed > 1:
            k, failed = k + 500, 0
            continue
        w = remote.health()
        if not w and not missed:  # one answer lost is not a worker switched off: it is asked once more
            missed = True
            time.sleep(3)
            continue
        missed = False
        if not remote.can_analyse(w):  # off, or without all it takes: the rest is left for the next suggestion
            st["error"] = "no GPU worker"
            return
        taken = bool(w.get("busy"))
        if not taken:
            st["waiting"], left = False, st["until"] - _now()
            immich.faces([a for a in chunk if a not in have])  # face boxes for the scorer
            try:
                score_missing(chunk, insist=True)
            except remote.WorkerTaken:  # by another job, since it said it was free
                taken = True
            st["until"] = max(st["until"], _now() + left)  # what it took is not time waited for it
            st["done"] = _analyzed(ids)
        if taken:
            if _now() >= st["until"]:
                st["error"] = STAYED_BUSY
                return
            st["waiting"] = True
            time.sleep(5)
        elif _analyzed(chunk) == tagged:  # the job failed: once more, then the next ones
            failed += 1
        else:  # a photo it gave nothing for (it cannot be read) is asked for again another time
            k, failed = k + 500, 0


def _filters(p):
    return [p.get(k) for k in POOL_KEYS]


def start_prepare(pid):
    """Analyse the project's pool in the background. If it is being done already, a busy worker is waited for from now
    on, and the new pool follows if the filters are others."""
    with prep_lock:
        st = prep.get(pid)
        if st and st["state"] == "running":
            st["until"] = _now() + BUSY_WAIT
            if st["pool"] is not None and st["pool"] != _filters(store.load(pid)):  # (None: not read yet)
                st["again"] = True
            return
        prep[pid] = {"state": "running", "total": 0, "done": 0, "error": None, "waiting": False, "again": False,
                     "pool": None, "until": _now() + BUSY_WAIT}

    def target():
        while True:
            try:
                prepare_pool(pid)
            except Exception as e:
                traceback.print_exc()
                prep[pid]["error"] = str(e)
            with prep_lock:
                if not prep[pid].pop("again", False):
                    prep[pid]["state"] = "done"
                    return
                prep[pid]["again"] = False
    i18n.thread(target, daemon=True).start()


def wait_prepare(pid, progress):
    """Wait until the pool is analysed (or given up on), saying so in the job bar; it can be cancelled. The analysis
    never waits for the job that waits here: that one has not asked the worker for anything yet."""
    said = None
    while (st := prep.get(pid) or {}).get("state") == "running":
        progress.check()
        waiting = bool(st.get("waiting"))
        if waiting != said:
            said = waiting
            progress.where(remote.NAME, True, waiting=waiting)
        time.sleep(2)


def analyse_pool(pid, progress):
    """Before suggesting: the whole pool analysed on the GPU worker if it is on (only what is new; usually already
    done). A busy one is waited for: usually it is this very analysis, started when the people or dates changed."""
    w = remote.health()
    if w and not remote.can_analyse(w):  # what it can give, the suggestion asks for itself
        remote.wait_free(progress, max_wait=BUSY_WAIT)
    elif w or (prep.get(pid) or {}).get("state") == "running":
        start_prepare(pid)
        wait_prepare(pid, progress)


def say_not_analyzed(p, chosen, progress):
    """Tell the user how many of the photos to choose from have no tags after all, whatever the reason. Not where
    nothing gives tags: the page asks about that before it suggests, and it would be said every time."""
    if suggest.tags_come():
        ids = pool_ids(p) or chosen  # without filters the pool is the whole library: only the ones chosen count
        if left := len(ids) - _analyzed(ids):
            progress.warn("Photos it could choose from that are not analyzed yet, so they have no sensitive photo "
                          f"warning nor quality scores: {left}")


def ensure_lyrics_ai(pid):
    """Older projects: understand the lyrics once (translation + photo description per line)."""
    p = store.load(pid)
    lines = p.get("lines") or []
    if lines and not all(l.get("ai") for l in lines):
        ai = lyrics_llm.annotate([l["text"] for l in lines], p.get("title", ""), p.get("people") or [],
                                 suggest.lyrics_language(p))

        def f(q):
            for line, a in zip(q.get("lines") or [], ai):
                line["ai"] = a
        store.update(pid, f)


def job_suggest(pid):
    def fn(progress):
        if store.load(pid).get("source") == "own":  # nothing to choose from: the images take turns
            store.update(pid, lambda p: own.spread(p, again=True), undo="spread the images", job=True)
            return
        ensure_lyrics_ai(pid)
        analyse_pool(pid, progress)
        with store.lock(pid):
            p = store.load(pid)
        if remote.available():
            progress.where(remote.NAME, True)
        else:  # no longer waiting for it
            progress.where(None)
        # suggest with the weights there are; relearning (~80 s) runs afterwards, in the background
        suggest.suggest(p, progress, score_missing)
        chosen = [s["asset"] for s in p["slots"] if s.get("asset")]
        meta = immich.asset_meta(chosen, p.get("people"))
        for a in {a for s in p["slots"] for a in s.get("alts", [])} - set(meta):
            inf = immich._info.get(a)
            if inf:  # alternatives: no faces (fetched if they end up being used)
                meta[a] = {"id": a, "date": inf["date"], "fav": inf["fav"], "name": inf["name"], "w": inf["w"], "h": inf["h"],
                           "video": inf.get("type") == "VIDEO", "duration": inf.get("duration") or 0.0}

        def f(q):
            q["slots"] = p["slots"]
            q["vectors"] = p.get("vectors")
            # what this suggestion was made with: the page says which settings changed since (apply on re-suggest)
            q["suggested_with"] = {k: p.get(k) for k in SUGGEST_KEYS}
            q.setdefault("assets", {}).update(meta)
        media.warm_clips(store.update(pid, f, undo="suggest the photos", job=True))
        try:  # with the suggestion safe: this may ask Immich again
            say_not_analyzed(p, chosen, progress)
        except Exception as e:
            print("photos not analysed not counted:", e)
        relearn_later()
    return fn


def own_files(asset_ids):
    return [f for a in sorted(asset_ids) if (f := own.path(a))]


def worker_takes(health, images):
    """A worker with older code would not find the project's own images: then the video is made here."""
    return bool(health) and (not images or bool(health.get("own_images")))


def job_render(pid, quality):
    def fn(progress):
        p = planning.ensure_plan(pid)  # the shots its plan was built from (stored only if they did not change)
        rev = p.get("edit_rev", 0)  # the edits this video includes
        vhash = planning.video_hash(p)
        d = store.PROJECTS / pid
        (d / "renders").mkdir(exist_ok=True)
        size = render.SIZES[quality]
        missing = [s["asset"] for s in p["slots"] if s.get("asset") and "faces" not in p.get("assets", {}).get(s["asset"], {})]
        if missing:
            p.setdefault("assets", {}).update(immich.asset_meta(missing, p.get("people")))
        name = f"{datetime.now():%Y%m%d-%H%M%S}-{quality}.mp4"
        out = d / "renders" / name
        done = False
        used = {s["asset"] for s in p["slots"] if s.get("asset")}
        used |= {sh["pair"] for sh in p["plan"].get("shots", []) if sh.get("pair")}
        images = own_files(used)
        if worker_takes(remote.wait_free(progress), images):
            progress.where(remote.NAME, True)
            light = {"title_overlay": p.get("title_overlay"), "song": {"duration": p["song"]["duration"]},
                     "subs": planning.subtitle_lines(p),
                     "slots": p["slots"], "plan": p["plan"],
                     "assets": {a: m for a, m in p["assets"].items() if a in used}}
            try:
                remote.render(light, d / p["song"]["file"], out, quality, progress, images)
                done = True
            except remote.WorkerGone as e:
                print("worker:", e, "-> rendering locally")
        if not done:
            progress.where(LOCAL_NAME, False)
            render.render({**p, "subs": planning.subtitle_lines(p)}, p["assets"], d / p["song"]["file"], out, size, progress,
                          use_original=quality.startswith("final"),
                          fps=render.FINAL_FPS if quality.startswith("final") else render.FPS)

        if quality.startswith("final"):
            try:
                learn.log_accepted(p)  # the version that was rendered, not what was edited meanwhile
            except Exception as e:
                print("feedback log failed:", e)

        def f(q):
            q.setdefault("renders", []).insert(0, {"file": name, "quality": quality, "rev": rev, "vhash": vhash,
                                                   "created": clock.now(),
                                                   "size": out.stat().st_size if out.exists() else None})
        store.update(pid, f)
    return fn


def _export_photo(aid, info, n):
    """(file name, bytes) of a shot's original photo for the export; HEIC becomes JPEG (editors choke on it)."""
    got = immich.fetch(aid, "original")
    if not got:
        return None
    name = Path((info or {}).get("name") or f"{aid}.jpg")
    data = got[0]
    if name.suffix.lower() in (".heic", ".heif", ".avif"):
        import io
        buf = io.BytesIO()
        im = render._open(data)
        icc = im.info.get("icc_profile")
        # editors choke on HEIC: near-lossless JPEG, full colour resolution, same colour profile
        im.convert("RGB").save(buf, "JPEG", quality=97, subsampling=0, icc_profile=icc) if icc else \
            im.convert("RGB").save(buf, "JPEG", quality=97, subsampling=0)
        data, name = buf.getvalue(), name.with_suffix(".jpg")
    return f"shot_{n:03d}_{name.name}", data


def job_export(pid):
    def fn(progress):
        import tempfile
        import zipfile
        p = planning.ensure_plan(pid)
        d = store.PROJECTS / pid
        (d / "exports").mkdir(exist_ok=True)
        missing = [s["asset"] for s in p["slots"] if s.get("asset") and "faces" not in p.get("assets", {}).get(s["asset"], {})]
        if missing:
            p.setdefault("assets", {}).update(immich.asset_meta(missing, p.get("people")))
        used = {s["asset"] for s in p["slots"] if s.get("asset")}
        used |= {sh["pair"] for sh in p["plan"].get("shots", []) if sh.get("pair")}
        with tempfile.TemporaryDirectory(dir=d / "exports") as tmp:
            tmp = Path(tmp)
            clips = None
            images = own_files(used)
            if worker_takes(remote.wait_free(progress), images):
                progress.where(remote.NAME, True)
                light = {"song": {"duration": p["song"]["duration"]}, "slots": p["slots"], "plan": p["plan"],
                         "assets": {a: m for a, m in p["assets"].items() if a in used}}
                try:
                    remote.clips(light, tmp / "clips.zip", lambda x: progress(0.85 * x), images)
                    with zipfile.ZipFile(tmp / "clips.zip") as z:
                        z.extractall(tmp / "clips")
                    clips = export.checked_clips(json.loads((tmp / "clips" / "clips.json").read_text()))
                except remote.WorkerGone as e:
                    print("worker:", e, "-> rendering the clips locally")
            if clips is None:
                progress.where(LOCAL_NAME, False)
                clips = render.render_clips(p, p["assets"], tmp / "clips", (1920, 1080), lambda x: progress(0.85 * x))
            photos, lost = [], 0
            for n, s in enumerate(p["slots"], 1):
                a = s.get("asset")
                if a and not (p["assets"].get(a) or {}).get("video"):
                    got = _export_photo(a, immich._info_one(a), n)
                    if got:  # on disk, not in memory: they are the originals of every shot
                        (tmp / f"photo_{n}").write_bytes(got[1])
                        photos.append((got[0], tmp / f"photo_{n}"))
                    else:
                        lost += 1
            if lost:
                progress.warn(f"Photos left out of the export because they could not be downloaded: {lost}")
            progress(0.95)
            name = f"{datetime.now():%Y%m%d-%H%M%S}-editable.zip"
            export.write_package(d / "exports" / name, p, tmp / "clips", clips, d / p["song"]["file"], photos,
                                 p.get("title") or "Slidesong", planning.subtitle_lines(p))

        def f(q):
            q.setdefault("exports", []).insert(0, {"file": name, "created": clock.now(),
                                                   "size": (d / "exports" / name).stat().st_size})
        store.update(pid, f)
    return fn


learning_lock = threading.Lock()
learning_prefs_lock = threading.Lock()  # tuning.json: levels and removed corrections


def relearn_later(force=False):
    """Refit the suggestion weights in the background when there are new corrections (never blocks a job)."""
    if not force and learn.corrections() == learn.status().get("corrections", -1) \
            and (learn.DATA / "learning.json").exists():
        return

    def run():
        if not learning_lock.acquire(blocking=False):
            return  # already learning
        try:
            learn.learn(store.all_projects())
        except Exception as e:
            print("learning failed:", e)
        finally:
            learning_lock.release()
    threading.Thread(target=run, daemon=True).start()
