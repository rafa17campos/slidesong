"""The version of a project.json and the steps that bring an older one up to date.

Each step takes a project from the version before it to its own and only moves data around (no network, no
audio): what needs those stays where the data is used. Projects are brought up to date at start (and so after
restoring a backup) and when read; a project saved by a newer Slidesong is refused rather than half understood.
To change what a project holds: add a step, raise VERSION, and test the step on a project as the step before
left it.
"""
import copy

VERSION = 1

# what every project has had since it is created
CREATED = {"title_overlay": "", "people": [], "date_from": None, "date_to": None, "theme": "", "pace": "normal",
           "lyrics": "", "song": None, "lines": [], "slots": [], "assets": {}, "excluded": [], "renders": [],
           "jobs": {}}


class TooNew(Exception):
    """Saved by a newer Slidesong."""


def _to_1(p):
    for k, v in CREATED.items():
        p.setdefault(k, copy.deepcopy(v))
    p.setdefault("source", "immich")  # made before projects had a kind: they were all of Immich photos


STEPS = {1: _to_1}  # step n brings a project from version n - 1 to n


def new(p: dict) -> dict:
    """A project being created: of the current version."""
    return {**p, "schema": VERSION}


def upgrade(p: dict) -> bool:
    """Bring `p` up to date in place; whether anything changed. TooNew for a project of a later version."""
    v = p.get("schema", 0)
    if not isinstance(v, int) or v > VERSION:
        raise TooNew(v)
    for n in range(v + 1, VERSION + 1):
        STEPS[n](p)
        p["schema"] = n
    return v != VERSION
