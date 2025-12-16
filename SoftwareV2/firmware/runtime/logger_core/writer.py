from __future__ import annotations

import json
import struct
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from .metrics import MetricsSampler, resolve_param_value
from .state import next_log_counter

ENTRY_STRUCT = struct.Struct("<I H B B f Q")
HEADER_STRUCT = struct.Struct("<4s B B I Q")
MAGIC = b"DLG2"
VERSION = 1


def apply_gain_offset(name: str, value: float, gain_offsets: dict[str, tuple[float, float]]) -> float:
    gain, offset = gain_offsets.get(name, (1.0, 0.0))
    return value * gain + offset


def build_metadata(selected: List[dict]) -> bytes:
    meta = []
    for entry in selected:
        p = entry["definition"]
        meta.append(
            {
                "id": int(p["id"]),
                "name": p["name"],
                "unit": p.get("unit", ""),
                "type": p.get("type", "f32"),
                "producer_loop": p.get("producer_loop", "unknown"),
                "producer_source": p.get("producer_source", "unknown"),
                "category": p.get("category", "uncategorized"),
                "log_rate_hz": entry.get("actual_rate_hz", entry.get("requested_rate_hz", 1)),
                "requested_rate_hz": entry.get("requested_rate_hz", 1),
            }
        )
    meta_bytes = json.dumps(meta).encode("utf-8")
    return meta_bytes


def write_log(
    selected: List[dict],
    base_rate_hz: int,
    output_dir: Path,
    counter_path: Path,
    cycles: int,
    gain_offsets: dict[str, tuple[float, float]],
    metrics_sampler: Optional[MetricsSampler],
) -> tuple[Path, int]:
    """Emit a `.dlg` file for the prepared schedule."""
    output_dir.mkdir(parents=True, exist_ok=True)
    abs_counter = next_log_counter(counter_path)
    timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    logfile = output_dir / f"log_{timestamp}_{abs_counter}.dlg"
    entries: list[bytes] = []
    entry_serial = abs_counter
    metrics_data: dict = {}
    for cycle in range(cycles):
        if metrics_sampler:
            metrics_data = metrics_sampler.sample()
        ts_us = int((cycle / base_rate_hz) * 1_000_000)
        for entry in selected:
            if cycle < entry["next_cycle"]:
                continue
            param = entry["definition"]
            raw_value = resolve_param_value(param, entry, metrics_data, entry["sample_index"])
            value = apply_gain_offset(param["name"], raw_value, gain_offsets)
            rate_byte = min(255, max(1, int(round(entry["actual_rate_hz"]))))
            entries.append(
                ENTRY_STRUCT.pack(
                    ts_us,
                    int(param["id"]),
                    rate_byte,
                    0,
                    float(value),
                    entry_serial,
                )
            )
            entry["sample_index"] += 1
            entry["next_cycle"] += entry["interval_cycles"]
            entry_serial += 1
    entry_count = len(entries)
    header = HEADER_STRUCT.pack(MAGIC, VERSION, 0, entry_count, abs_counter)
    metadata_bytes = build_metadata(selected)
    metadata_length = struct.pack("<I", len(metadata_bytes))
    with logfile.open("wb") as fp:
        fp.write(header)
        fp.write(metadata_length)
        fp.write(metadata_bytes)
        fp.writelines(entries)
    return logfile, entry_count
