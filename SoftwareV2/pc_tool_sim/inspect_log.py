#!/usr/bin/env python3
import argparse
import struct
from pathlib import Path

HEADER_STRUCT = struct.Struct("<4s B B I Q")
ENTRY_STRUCT = struct.Struct("<I H B B f Q")


def read_log(path: Path) -> tuple[dict, list[dict]]:
    with path.open("rb") as fp:
        header_data = fp.read(HEADER_STRUCT.size)
        magic, version, _reserved, entry_count, log_counter = HEADER_STRUCT.unpack(header_data)
        if magic != b"DLG2":
            raise SystemExit("Not a DLG2 file")
        entries = []
        for _ in range(entry_count):
            chunk = fp.read(ENTRY_STRUCT.size)
            if not chunk:
                break
            ts_us, param_id, rate, _typ, value, abs_counter = ENTRY_STRUCT.unpack(chunk)
            entries.append(
                {
                    "ts_us": ts_us,
                    "param_id": param_id,
                    "rate": rate,
                    "value": value,
                    "abs_counter": abs_counter,
                }
            )
        header = {"version": version, "entry_count": entry_count, "log_counter": log_counter}
        return header, entries


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect a DLG2 log file")
    parser.add_argument("logfile", type=Path)
    args = parser.parse_args()

    header, entries = read_log(args.logfile)
    print(f"Header: {header}")
    print(f"Loaded {len(entries)} entries")
    for sample in entries[:5]:
        print(sample)


if __name__ == "__main__":
    main()
