"""Time limits of a GPU worker job (s), shared by the worker, which stops a job past its limit, and its client, which
stops waiting WAIT_SLACK s after it. Generous: a worker's first jobs also download models."""
import math

JOB_BASE = 1800
MAX = 24 * 3600  # no job runs longer, whatever a client sends
GRACE = 120  # the worker gives up on a job that does not stop this long after its limit, and takes other jobs
WAIT_SLACK = 600  # the client waits this long past the limit: more than GRACE, so the worker always ends it first
SONG = 600  # a song whose length is not known
PER_ITEM = 10  # a photo to score or tag (and a video on its preview)
DEEP_ITEM = 120  # an item with video_mode deep, until the worker knows which are videos and how long
DEEP_VIDEO = 60  # a video analysed deep: its lookup, probe and preview…
DEEP_FRAME = 30  # …and each frame of it (read through Immich, then analysed)


def finite(v, default=0.0) -> float:
    """A length or count sent by a client, within 0..MAX; `default` when it is not a finite number."""
    try:
        x = float(v)
    except (TypeError, ValueError, OverflowError):
        return default
    return min(max(x, 0.0), MAX) if math.isfinite(x) else default


def job_limit(kind, items=0, seconds=0.0, deep=False) -> float:
    """How long a job may run: `items` photos for score / tag, a song of `seconds` for render / clips / transcribe."""
    if kind in ("score", "tag"):
        return min(JOB_BASE + (DEEP_ITEM if deep else PER_ITEM) * finite(items), MAX)
    return min(JOB_BASE + (10 if kind == "transcribe" else 30) * finite(seconds), MAX)


def song_limit(kind, project) -> float:
    """job_limit of a render / clips job of `project`, by its song's duration (SONG when it says none)."""
    song = project.get("song") if isinstance(project, dict) else None
    return job_limit(kind, seconds=finite(song.get("duration") if isinstance(song, dict) else None) or SONG)


def deep_limit(items, frames) -> float:
    """A video_mode deep job once its videos are known: `items` as in fast, plus each video's `frames` (a count per
    video analysed deep)."""
    return min(JOB_BASE + PER_ITEM * finite(items) + sum(DEEP_VIDEO + DEEP_FRAME * finite(f) for f in frames), MAX)
