from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List

import csv


@dataclass(frozen=True)
class ChannelDefinition:
    channel_id: int
    name: str
    rate_hz: int
    dlc_bytes: int
    gain: float
    offset: float

    @property
    def type_hint(self) -> str:
        size_map = {1: "uint8", 2: "uint16", 4: "uint32"}
        return size_map.get(self.dlc_bytes, f"byte[{self.dlc_bytes}]")


@dataclass
class LogConfiguration:
    base_name: str
    channels: List[ChannelDefinition]

    @classmethod
    def from_csv(cls, path: Path) -> "LogConfiguration":
        rows: List[List[str]] = []
        with path.open("r", newline="", encoding="utf-8") as handle:
            reader = csv.reader(handle)
            for row in reader:
                if not row:
                    continue
                rows.append([cell.strip() for cell in row])
        if len(rows) < 6:
            raise ValueError("logconfig.csv requires at least six populated rows")

        base_name = rows[0][0] if rows[0] else "session"
        channel_ids = [int(value) for value in rows[1] if value]
        length = len(channel_ids)
        if length == 0:
            raise ValueError("logconfig.csv does not define channels")

        def parse_row(row: List[str], cast, default):
            values: List = []
            for index in range(length):
                cell = row[index] if index < len(row) else ""
                if cell == "":
                    values.append(default)
                else:
                    values.append(cast(cell))
            return values

        names = parse_row(rows[2], lambda s: s, "")
        rates = parse_row(rows[3], int, 0)
        dlc = parse_row(rows[4], int, 1)
        gains = parse_row(rows[5], float, 1.0)
        offsets_source = rows[6] if len(rows) > 6 else []
        offsets = parse_row(offsets_source, float, 0.0)

        channels = [
            ChannelDefinition(
                channel_id=channel_ids[i],
                name=names[i] or f"ch{channel_ids[i]}",
                rate_hz=max(rates[i], 1),
                dlc_bytes=max(dlc[i], 1),
                gain=gains[i],
                offset=offsets[i],
            )
            for i in range(length)
        ]
        return cls(base_name=base_name, channels=channels)

    def iter_channels(self) -> Iterable[ChannelDefinition]:
        return iter(self.channels)

    def max_payload_bytes(self, send_rate_hz: int) -> int:
        payload = 0
        send_rate_hz = max(send_rate_hz, 1)
        for channel in self.channels:
            slots_per_packet = max(channel.rate_hz // send_rate_hz, 1)
            payload += channel.dlc_bytes * slots_per_packet
        return payload

    def summary(self) -> str:
        lines = [f"base name : {self.base_name}", f"channels : {len(self.channels)}"]
        for channel in self.channels:
            lines.append(
                f"  id={channel.channel_id:04d} name={channel.name} rate={channel.rate_hz}Hz size={channel.dlc_bytes}B"
            )
        return "\n".join(lines)
