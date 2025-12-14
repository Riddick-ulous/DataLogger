#!/usr/bin/env python3
import argparse
import json
import struct
from pathlib import Path

HEADER_STRUCT = struct.Struct("<4s B B I Q")
ENTRY_STRUCT = struct.Struct("<I H B B f Q")


def convert(log_path: Path, output: Path) -> None:
    with log_path.open("rb") as fp:
        header_data = fp.read(HEADER_STRUCT.size)
        magic, version, _reserved, entry_count, log_counter = HEADER_STRUCT.unpack(header_data)
        if magic != b"DLG2":
            raise SystemExit("Unsupported magic")
        meta_len_data = fp.read(4)
        if len(meta_len_data) != 4:
            raise SystemExit("Missing metadata length")
        (meta_len,) = struct.unpack("<I", meta_len_data)
        metadata = json.loads(fp.read(meta_len).decode("utf-8"))
        entries = []
        for _ in range(entry_count):
            chunk = fp.read(ENTRY_STRUCT.size)
            if not chunk:
                break
            ts_us, param_id, rate, _typ, value, abs_counter = ENTRY_STRUCT.unpack(chunk)
            entries.append(
                {
                    "timestamp_us": ts_us,
                    "param_id": param_id,
                    "rate_hint": rate,
                    "value": value,
                    "abs_counter": abs_counter,
                }
            )
    payload = {
        "header": {"version": version, "entry_count": entry_count, "log_counter": log_counter},
        "metadata": metadata,
        "entries": entries,
    }
    output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote JSON log to {output}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Convert .dlg to JSON")
    parser.add_argument("logfile", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    output = args.output or args.logfile.with_suffix(".json")
    convert(args.logfile, output)


if __name__ == "__main__":
    main()
