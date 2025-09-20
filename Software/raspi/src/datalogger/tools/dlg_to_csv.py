from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Iterable

from datalogger.storage.log_format import ParsedDescriptor, iter_frames, parse_header


def _decode_payload(payload: bytes, descriptors: Iterable[ParsedDescriptor]) -> list[float]:
    values: list[float] = []
    offset = 0
    for desc in descriptors:
        raw = int.from_bytes(payload[offset:offset + desc.storage_bytes], "little", signed=False)
        offset += desc.storage_bytes
        values.append(raw * desc.gain + desc.offset)
    return values


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Convert .dlg log files to CSV")
    parser.add_argument("input", type=Path, help="path to the .dlg file")
    parser.add_argument("--output", type=Path, help="destination CSV path")
    parser.add_argument("--include-header-info", action="store_true", help="write header metadata as commented rows")
    args = parser.parse_args(argv)

    data = args.input.read_bytes()
    descriptors, info, offset = parse_header(data)

    output_path = args.output or args.input.with_suffix(".csv")
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        if args.include_header_info:
            writer.writerow([f"# session_id={info['session_id']}"])
            writer.writerow([f"# start_ns={info['start_ns']}"])
            writer.writerow([f"# var_count={info['var_count']}"])
        header = ["frame_index", "monotonic_ns"] + [desc.name for desc in descriptors]
        writer.writerow(header)
        for index, monotonic_ns, payload, _ in iter_frames(data, offset):
            values = _decode_payload(payload, descriptors)
            writer.writerow([index, monotonic_ns, *values])

    print(f"CSV written to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
