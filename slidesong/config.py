"""Settings from the environment: SLIDESONG_<NAME>."""
import os
from pathlib import Path


def env(name: str, default=None):
    return os.environ.get(f"SLIDESONG_{name}") or default


_said = set()


def token(name: str) -> str:
    """A shared secret from the environment; "" (as if it were not set) while it is still the example files' one,
    which anybody can read there."""
    value = os.environ.get(name, "").strip()
    if value.startswith("change-me"):
        if name not in _said:
            _said.add(name)
            print(f"{name} is still the example's: left aside until it is changed (openssl rand -hex 32 makes a good one)")
        return ""
    return value


DATA = Path(env("DATA") or Path(__file__).resolve().parent.parent / "data")
