"""Timestamps the page reads carry their offset: without it, a browser in another time zone than the server's
(a container left in UTC, the default) reads them hours off."""
from datetime import datetime


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def aware(s):
    """A stored timestamp with its offset. Those written before had none: they are in the server's local time."""
    try:
        return datetime.fromisoformat(s).astimezone().isoformat() if s else s
    except (TypeError, ValueError):
        return s
