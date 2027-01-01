"""Backups: a zip of what cannot be made again, laid out like the data folder.

Restoring is unzipping it over the data folder with the app stopped (see README). Included:
- each project: project.json, its undo history and its song (optionally the videos made);
- the learning log and its state (feedback.jsonl, learning.json), the learned weights (weights.json) and the
  levels set by hand and corrections removed (tuning.json);
- the photo scores computed on the GPU (scores.sqlite, copied consistently with SQLite's backup API) and which
  scorer made them (scorer.json).
Left out, as they are made again on demand: caches, snippets, photo exports, models and place names.
"""
import hashlib
import json
import os
import sqlite3
import tempfile
import time
import zipfile
from contextlib import ExitStack
from pathlib import Path

from . import clock

FORMAT = 1
MANIFEST = "backup-manifest.json"
PROJECT_FILES = ("project.json", "history.json")
# of the data folder itself, in a whole backup (beside scores.sqlite)
WHOLE_FILES = ("feedback.jsonl", "learning.json", "weights.json", "tuning.json", "scorer.json")
# already compressed: stored as they are
STORED = {".mp3", ".mp4", ".m4a", ".wav", ".ogg", ".flac", ".aac", ".mov"}


def _own(folder: Path, name) -> Path | None:
    """The file `name` of `folder` itself: not one elsewhere, by a path or by a link. A restored project.json may say
    anything, and what it names would go in the next backup."""
    if not isinstance(name, str) or not name or Path(name).name != name or "\\" in name:
        return None
    f = folder / name
    return f if f.is_file() and not f.is_symlink() else None


def project_files(d: Path, p: dict, videos: bool) -> list[Path]:
    """The files of one project that go in a backup."""
    out = [_own(d, n) for n in PROJECT_FILES]
    out.append(_own(d, (p.get("song") or {}).get("file")))
    out += [_own(d / "images", f.name) for f in sorted(d.glob("images/*"))]  # there is no other copy
    if videos:
        out += [_own(d / "renders", r.get("file")) for r in p.get("renders") or []]
    return [f for f in out if f]


def videos_size(d: Path, p: dict) -> int:
    return sum(f.stat().st_size for f in project_files(d, p, True) if f.parent.name == "renders")


def _add(zf: zipfile.ZipFile, src, name: str, files: list):
    """Add a file: a path, or one already open (what it held then, even if it was replaced or removed since).
    The manifest gets the bytes actually read."""
    h = hashlib.sha256()
    size = 0
    with (src if hasattr(src, "read") else open(src, "rb")) as fi:
        st = os.fstat(fi.fileno())
        info = zipfile.ZipInfo(name, max(time.localtime(st.st_mtime)[:6], (1980, 1, 1, 0, 0, 0)))
        info.external_attr = (st.st_mode & 0xFFFF) << 16
        info.compress_type = zipfile.ZIP_STORED if Path(name).suffix.lower() in STORED else zipfile.ZIP_DEFLATED
        with zf.open(info, "w", force_zip64=True) as fo:
            while chunk := fi.read(1 << 20):
                h.update(chunk)
                size += len(chunk)
                fo.write(chunk)
    files.append({"path": name, "size": size, "sha256": h.hexdigest()})


def _add_bytes(zf: zipfile.ZipFile, data: bytes, name: str, files: list):
    zf.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
    files.append({"path": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})


def build(dest: Path, *, data: Path, projects: list[tuple[str, Path]], videos: bool, whole: bool,
          project_lock, learn_lock, scores_lock, scores_db: Path, app_version: str = "") -> dict:
    """Write the backup zip to `dest`; returns its manifest.

    `projects` are (id, folder); each project.json and its undo history are read, and the song, images and videos
    they name opened, under the project's lock (project_lock(pid)), so an edit in flight is either fully in or out
    and a song uploaded meanwhile does not go with the old analysis. They are read after, without holding up edits:
    an open file keeps what it had when replaced or removed. One already gone is left out. `whole` adds the learning
    and the photo scores."""
    files: list[dict] = []
    done = []
    with zipfile.ZipFile(dest, "w", allowZip64=True) as zf:
        for pid, d in projects:
            raw = {}
            with ExitStack() as opened:
                with project_lock(pid):
                    for n in PROJECT_FILES:
                        try:
                            raw[n] = (d / n).read_bytes()
                        except FileNotFoundError:
                            pass
                    if "project.json" not in raw:  # deleted meanwhile
                        continue
                    p = json.loads(raw["project.json"])  # one read: the files listed are the ones it names
                    held = []
                    for f in project_files(d, p, videos):
                        if f.parent != d or f.name not in PROJECT_FILES:
                            try:
                                held.append((opened.enter_context(open(f, "rb")), f))
                            except FileNotFoundError:  # a video removed meanwhile
                                pass
                for n, b in raw.items():
                    _add_bytes(zf, b, f"projects/{pid}/{n}", files)
                for fh, f in held:
                    _add(zf, fh, f"projects/{pid}/{f.relative_to(d).as_posix()}", files)
            done.append({"id": pid, "title": p.get("title"), "frozen": bool(p.get("frozen"))})
        if whole:
            with learn_lock:
                for n in WHOLE_FILES:
                    if (data / n).exists():
                        _add_bytes(zf, (data / n).read_bytes(), n, files)
            if scores_db.exists():
                with tempfile.TemporaryDirectory(dir=dest.parent) as t:
                    copy = Path(t) / "scores.sqlite"
                    with scores_lock, sqlite3.connect(scores_db, timeout=30) as src, sqlite3.connect(copy) as dst:
                        src.backup(dst)
                    dst.close()
                    _add(zf, copy, "scores.sqlite", files)
        manifest = {
            "format": FORMAT,
            "made": clock.now(),
            "app": app_version,
            "whole": whole,
            "videos": videos,
            "projects": done,
            "files": files,
        }
        zf.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1), compress_type=zipfile.ZIP_DEFLATED)
    return manifest


def verify(path: Path) -> list[str]:
    """Problems found in a backup zip (empty when every file is there with its checksum)."""
    problems = []
    with zipfile.ZipFile(path) as zf:
        m = json.loads(zf.read(MANIFEST))
        for f in m["files"]:
            h = hashlib.sha256()
            try:
                with zf.open(f["path"]) as fi:
                    while chunk := fi.read(1 << 20):
                        h.update(chunk)
            except KeyError:
                problems.append(f"{f['path']} is missing")
                continue
            if h.hexdigest() != f["sha256"]:
                problems.append(f"{f['path']} does not match")
    return problems
