"""Undo / redo of the user's edits.

Before an edit, the editable part of the project (settings, shots, exclusions, per-shot choices, captions,
subtitle marks) is saved as a snapshot with a label the page shows ("Deshacer: cambiar la foto del plano 4").
Undo puts the last snapshot back and keeps the current state for redo. Edits in a row on the same control
(a slider being dragged, a title being typed) collapse into one step. A new song or a new analysis clears the
history: older shots no longer fit the song's timing.

Stored next to the project as history.json: at most MAX steps and MAX_BYTES (a step holds every shot, with its
alternatives and reasons).
"""
import copy
import json
import time
from pathlib import Path

from . import schema

MAX = 50
MAX_BYTES = 4 << 20  # the oldest steps go first; the last one is always kept
MERGE_S = 8.0  # edits on the same control closer than this become one undo step

SETTINGS = ("title", "title_overlay", "people", "date_from", "date_to", "theme", "pace", "lyrics", "album_id",
            "order", "videos", "flex_days", "learned", "shirtless", "subtitles", "motion", "avoid", "tuning", "lyrics_lang")
STATE = SETTINGS + ("slots", "excluded", "shot_overrides", "pair_overrides", "transition_overrides", "move",
                    "captions", "images")
# A project's kind no longer changes, but undo steps from before (when it could) still carry it, and the photos
# a new song keeps for the next analysis: put them back only when the step has them.
OPTIONAL = ("source", "slots_kept")
_MISSING = "__missing__"
# fields every project has (schema.py): in a step recorded before it had them, missing means their old default
# (no kind was an Immich project), never that they go away
DEFAULTS = {**schema.CREATED, "source": "immich"}


def snapshot(p: dict) -> dict:
    s = {k: copy.deepcopy(p.get(k, _MISSING)) for k in STATE + OPTIONAL}
    s["line_subs"] = [l.get("sub") for l in p.get("lines") or []]  # the 💬 marks live on the lyric lines
    return s


def restore(p: dict, s: dict):
    for k in STATE:
        v = s.get(k, _MISSING)
        if v == _MISSING:
            if k in DEFAULTS:
                p[k] = copy.deepcopy(DEFAULTS[k])
            else:
                p.pop(k, None)
        else:
            p[k] = copy.deepcopy(v)
    for k in OPTIONAL:
        if k in s:
            if s[k] == _MISSING:
                if k in DEFAULTS:
                    p[k] = copy.deepcopy(DEFAULTS[k])
                else:
                    p.pop(k, None)
            else:
                p[k] = copy.deepcopy(s[k])
    subs = s.get("line_subs") or []
    for line, sub in zip(p.get("lines") or [], subs):
        if sub is None:
            line.pop("sub", None)
        else:
            line["sub"] = sub


def _file(d: Path) -> Path:
    return d / "history.json"


_labels: dict[Path, tuple] = {}  # history.json -> (its stat, the next undo / redo labels): a poll reads no more


def _stat(d: Path):
    try:
        st = _file(d).stat()
    except OSError:
        return None
    return st.st_ino, st.st_mtime_ns, st.st_size


def _summary(h: dict) -> dict:
    return {"undo": h["undo"][-1]["label"] if h["undo"] else None,
            "redo": h["redo"][-1]["label"] if h["redo"] else None}


def read(d: Path) -> dict:
    try:
        return json.loads(_file(d).read_text())
    except (OSError, ValueError):
        return {"undo": [], "redo": []}


def write(d: Path, h: dict):
    """Atomic. Over MAX_BYTES, the oldest undo steps go first, then the furthest redo ones (one of each stays)."""
    parts = {k: [json.dumps(e, ensure_ascii=False, default=str) for e in h[k]] for k in ("undo", "redo")}
    size = sum(len(x) + 2 for v in parts.values() for x in v)
    for k in ("undo", "redo"):
        while size > MAX_BYTES and len(parts[k]) > 1:
            size -= len(parts[k].pop(0)) + 2
            h[k].pop(0)
    tmp = d / "history.json.tmp"
    tmp.write_text('{"undo": [' + ", ".join(parts["undo"]) + '], "redo": [' + ", ".join(parts["redo"]) + "]}")
    tmp.replace(_file(d))
    _labels[_file(d)] = (_stat(d), _summary(h))


def push(d: Path, label: str, before: dict, key: str | None = None, feedback: int | None = None):
    """Record the state before an edit. `key` names the control, to merge a run of edits on it."""
    h = read(d)
    now = time.time()
    last = h["undo"][-1] if h["undo"] else None
    if not (key and last and last.get("key") == key and now - last.get("ts", 0) < MERGE_S):
        h["undo"].append({"label": label, "key": key, "ts": now, "state": before, "feedback": feedback})
        h["undo"] = h["undo"][-MAX:]
    else:
        last["ts"] = now  # same control, still moving: keep the state from before the first edit
    h["redo"] = []
    write(d, h)


def summary(d: Path) -> dict:
    """The labels of the next undo / redo. The file is read only when it changed (by another process, a restore…)."""
    st = _stat(d)
    got = _labels.get(_file(d))
    if not (got and got[0] == st):
        got = (st, _summary(read(d)))
        _labels[_file(d)] = got
    return dict(got[1])


def step(d: Path, p: dict, direction: str, save=None):
    """Undo or redo one step on the project dict (in place). Returns the step's entry, or None. `save(p)` stores the
    project first: if that fails, the history is left as it was."""
    h = read(d)
    src, dst = (h["undo"], h["redo"]) if direction == "undo" else (h["redo"], h["undo"])
    if not src:
        return None
    entry = src.pop()
    dst.append({**{k: v for k, v in entry.items() if k != "forgotten"},
                "state": snapshot(p), "ts": 0})  # ts 0: never merged with the next edit
    restore(p, entry["state"])
    if save:
        save(p)
    write(d, h)
    return entry


def note_forgotten(d: Path, events: list):
    """Keep with the step just undone the corrections that went with it, for its redo to put them back."""
    h = read(d)
    if h["redo"] and events:
        h["redo"][-1]["forgotten"] = events
        write(d, h)


def clear(d: Path):
    _file(d).unlink(missing_ok=True)
    _labels.pop(_file(d), None)
