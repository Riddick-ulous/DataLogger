from __future__ import annotations

import json
import struct
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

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


def _collect_entries(
    selected: List[dict],
    base_rate_hz: int,
    start_cycle: int,
    cycles: int,
    entry_serial: int,
    gain_offsets: dict[str, tuple[float, float]],
    metrics_sampler: Optional[MetricsSampler],
) -> Tuple[List[bytes], int]:
    entries: list[bytes] = []
    metrics_data: dict = {}
    for offset in range(cycles):
        if metrics_sampler:
            metrics_data = metrics_sampler.sample()
        global_cycle = start_cycle + offset
        ts_us = int((global_cycle / base_rate_hz) * 1_000_000)
        for entry in selected:
            if global_cycle < entry["next_cycle"]:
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
    return entries, entry_serial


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
    entries, _ = _collect_entries(
        selected,
        base_rate_hz,
        start_cycle=0,
        cycles=cycles,
        entry_serial=abs_counter,
        gain_offsets=gain_offsets,
        metrics_sampler=metrics_sampler,
    )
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


class LogSessionWriter:
    """Incrementally append log entries to a single file until finalized."""

    def __init__(
        self,
        selected: List[dict],
        base_rate_hz: int,
        output_dir: Path,
        counter_path: Path,
        gain_offsets: dict[str, tuple[float, float]],
        metrics_sampler: Optional[MetricsSampler],
    ):
        self.selected = selected
        self.base_rate_hz = base_rate_hz
        self.output_dir = output_dir
        self.gain_offsets = gain_offsets
        self.metrics_sampler = metrics_sampler
        self.counter_path = counter_path
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.abs_counter = next_log_counter(counter_path)
        timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
        self.logfile = output_dir / f"log_{timestamp}_{self.abs_counter}.dlg"
        self.fp = self.logfile.open("wb")
        self.entry_serial = self.abs_counter
        self.entry_count = 0
        self.global_cycle = 0
        self._write_header()

    def _write_header(self) -> None:
        metadata_bytes = build_metadata(self.selected)
        metadata_length = struct.pack("<I", len(metadata_bytes))
        header = HEADER_STRUCT.pack(MAGIC, VERSION, 0, 0, self.abs_counter)
        self.fp.write(header)
        self.fp.write(metadata_length)
        self.fp.write(metadata_bytes)
        self.fp.flush()

    def append_chunk(self, cycles: int) -> int:
        entries, self.entry_serial = _collect_entries(
            self.selected,
            self.base_rate_hz,
            start_cycle=self.global_cycle,
            cycles=cycles,
            entry_serial=self.entry_serial,
            gain_offsets=self.gain_offsets,
            metrics_sampler=self.metrics_sampler,
        )
        if entries:
            self.fp.writelines(entries)
            self.fp.flush()
        self.entry_count += len(entries)
        self.global_cycle += cycles
        return len(entries)

    def finalize(self) -> tuple[Path, int, int]:
        try:
            self.fp.seek(6)
            self.fp.write(struct.pack("<I", self.entry_count))
        finally:
            self.fp.close()
        return self.logfile, self.entry_count, self.abs_counter
