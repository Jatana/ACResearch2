"""Shared runtime helpers for bounded corpus evaluations."""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import signal
from typing import Any, Iterator


class ConversionTimeoutError(TimeoutError):
    """A document exceeded the declared per-file conversion budget."""


@contextmanager
def conversion_time_limit(seconds: float | None) -> Iterator[None]:
    if seconds is None or seconds <= 0:
        yield
        return

    def timed_out(_signum, _frame):
        raise ConversionTimeoutError(f"conversion exceeded {seconds:g} seconds")

    previous_handler = signal.getsignal(signal.SIGALRM)
    signal.signal(signal.SIGALRM, timed_out)
    previous_timer = signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, *previous_timer)
        signal.signal(signal.SIGALRM, previous_handler)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
