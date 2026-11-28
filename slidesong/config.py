"""Settings from the environment: SLIDESONG_<NAME>."""
import os
from pathlib import Path


def env(name: str, default=None):
    return os.environ.get(f"SLIDESONG_{name}") or default


DATA = Path(env("DATA") or Path(__file__).resolve().parent.parent / "data")
