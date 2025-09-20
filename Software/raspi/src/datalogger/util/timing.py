from __future__ import annotations

import time


def monotonic_time_ns() -> int:
    try:
        return time.monotonic_ns()
    except AttributeError:  # pragma: no cover
        return int(time.monotonic() * 1_000_000_000)
