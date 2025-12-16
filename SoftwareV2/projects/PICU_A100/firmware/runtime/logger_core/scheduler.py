from __future__ import annotations

import math
from typing import List


def prepare_schedule(selected: List[dict]) -> int:
    """Attach scheduler metadata (intervals, counters) to each entry."""
    if not selected:
        raise SystemExit("No enabled log entries found in log layout.")
    base_rate = max(int(math.ceil(entry["requested_rate_hz"])) for entry in selected)
    if base_rate < 1:
        base_rate = 1
    for entry in selected:
        desired = entry["requested_rate_hz"]
        if desired <= 0:
            desired = 1.0
        interval = max(1, int(round(base_rate / desired)))
        entry["interval_cycles"] = interval
        entry["next_cycle"] = 0
        entry["sample_index"] = 0
        entry["actual_rate_hz"] = base_rate / interval
    return base_rate
