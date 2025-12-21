from __future__ import annotations

import argparse
import json
import math
import random
import threading
import time
from pathlib import Path
from queue import Queue
from typing import Iterable, List, Optional

import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import simple_toml  # type: ignore


def load_dynamic_table_entries(path: Path) -> List[dict]:
    data = simple_toml.load(path)
    return list(data.get("entries", []))


def _value_from_parameter(parameter: str, tick: float, index: int) -> float:
    base = math.sin(tick + index * 0.3)
    if "percent" in parameter.lower():
        return max(0.0, min(100.0, 50.0 + base * 40.0 + random.uniform(-3, 3)))
    if "temp" in parameter.lower():
        return 35.0 + base * 15.0 + random.uniform(-1.0, 1.0)
    if "brake" in parameter.lower():
        return max(0.0, 80.0 + base * 20.0 + random.uniform(-5.0, 5.0))
    return base * 10.0 + random.uniform(-2.0, 2.0)


def iter_dummy_frames(entries: List[dict], interval: float = 0.5) -> Iterable[dict]:
    if not entries:
        return
    tick = 0.0
    while True:
        timestamp = time.time()
        for idx, entry in enumerate(entries):
            parameter = entry.get("parameter")
            if not parameter:
                continue
            value = _value_from_parameter(parameter, tick, idx)
            yield {
                "timestamp": timestamp,
                "parameter": parameter,
                "value": value,
            }
        tick += interval
        time.sleep(interval)


class DummyStreamSource(threading.Thread):
    """Background helper that pushes JSON-line frames into a queue."""

    def __init__(self, entries: List[dict], queue: Queue, *, interval: float = 0.5):
        super().__init__(daemon=True)
        self.entries = entries
        self.queue = queue
        self.interval = interval
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        if not self.entries:
            return
        tick = 0.0
        while not self._stop_event.is_set():
            timestamp = time.time()
            for idx, entry in enumerate(self.entries):
                parameter = entry.get("parameter")
                if not parameter:
                    continue
                value = _value_from_parameter(parameter, tick, idx)
                frame = {
                    "timestamp": timestamp,
                    "parameter": parameter,
                    "value": value,
                }
                self.queue.put(frame)
            tick += self.interval
            if self._stop_event.wait(self.interval):
                break


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Emit dummy live-data stream as JSON lines.")
    parser.add_argument("--dynamic-table", type=Path, required=True, help="Path to dynamic_table TOML")
    parser.add_argument("--interval", type=float, default=0.5, help="Update interval in seconds")
    parser.add_argument("--frames", type=int, help="Optional number of frames to output (per parameter)")
    args = parser.parse_args()

    table_path = args.dynamic_table if args.dynamic_table.is_absolute() else Path.cwd() / args.dynamic_table
    if not table_path.exists():
        raise SystemExit(f"Dynamic table not found: {table_path}")
    entries = load_dynamic_table_entries(table_path)
    if not entries:
        raise SystemExit("Dynamic table has no entries.")
    count = 0
    max_frames = args.frames if args.frames and args.frames > 0 else None
    try:
        for frame in iter_dummy_frames(entries, args.interval):
            print(json.dumps(frame))
            count += 1
            if max_frames and count >= max_frames * len(entries):
                break
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    _cli()
