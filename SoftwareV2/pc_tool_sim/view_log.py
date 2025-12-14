#!/usr/bin/env python3
"""Simple viewer that prints parameter values over time."""
import argparse
import json
import struct
from pathlib import Path

HEADER_STRUCT = struct.Struct("<4s B B I Q")
ENTRY_STRUCT = struct.Struct("<I H B B f Q")


def load_log(path: Path):
    with path.open("rb") as fp:
        header_data = fp.read(HEADER_STRUCT.size)
        magic, version, _reserved, entry_count, log_counter = HEADER_STRUCT.unpack(header_data)
        if magic != b"DLG2":
            raise SystemExit("Unsupported log format")
        meta_len = struct.unpack("<I", fp.read(4))[0]
        metadata = json.loads(fp.read(meta_len).decode("utf-8"))
        meta_map = {int(m["id"]): m for m in metadata}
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
                    "value": value,
                    "rate": rate,
                    "abs_counter": abs_counter,
                }
            )
        header = {"version": version, "entry_count": entry_count, "log_counter": log_counter}
        return header, meta_map, entries


def print_entries(meta_map: dict, entries: list, filter_name: str, limit: int) -> None:
    name_to_id = {m["name"]: pid for pid, m in meta_map.items()}
    pid_filter = name_to_id.get(filter_name) if filter_name else None
    count = 0
    for entry in entries:
        if pid_filter is not None and entry["param_id"] != pid_filter:
            continue
        meta = meta_map.get(entry["param_id"], {})
        name = meta.get("name", f"id{entry['param_id']}")
        unit = meta.get("unit", "")
        print(f"ts={entry['timestamp_us']:>8}us | {name:<20} | {entry['value']:.3f} {unit}")
        count += 1
        if limit and count >= limit:
            break
    if count == 0:
        print("No entries match the given filter")


def main() -> None:
    parser = argparse.ArgumentParser(description="View parameter values from a log")
    parser.add_argument("logfile", type=Path)
    parser.add_argument("--param", help="parameter name to filter", default=None)
    parser.add_argument("--limit", type=int, default=20, help="number of rows to print (0 = all)")
    args = parser.parse_args()

    header, meta_map, entries = load_log(args.logfile)
    print(f"Log counter {header['log_counter']} entries={header['entry_count']} params={len(meta_map)}")
    if not args.param:
        print("Available parameters:")
        for m in meta_map.values():
            print(f"  {m['name']} (id={m['id']}, unit={m['unit']})")
    limit = args.limit if args.limit > 0 else 0
    print_entries(meta_map, entries, args.param, limit)


if __name__ == "__main__":
    main()
