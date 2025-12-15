#!/usr/bin/env python3
import argparse
import struct
import sys
import json
from pathlib import Path

SYSADMIN_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = SYSADMIN_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.append(str(SCRIPTS_DIR))

import simple_toml

HEADER_STRUCT = struct.Struct("<4s B B I Q")
ENTRY_STRUCT = struct.Struct("<I H B B f Q")


def load_params(path: Path) -> dict[int, str]:
    data = simple_toml.load(path)
    return {int(entry["id"]): entry["name"] for entry in data.get("parameters", [])}


def read_log(path: Path) -> tuple[list[dict], list[dict]]:
    with path.open("rb") as fp:
        header = fp.read(HEADER_STRUCT.size)
        magic, version, _reserved, entry_count, log_counter = HEADER_STRUCT.unpack(header)
        if magic != b"DLG2":
            raise SystemExit("Invalid log magic")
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
            entries.append({"ts_us": ts_us, "param_id": param_id, "value": value, "abs_counter": abs_counter})
        return metadata, entries


def verify_counter(entries: list[dict], param_id: int) -> None:
    observed = [e for e in entries if e["param_id"] == param_id]
    if not observed:
        raise SystemExit(f"Parameter id {param_id} not found in log")
    for idx, entry in enumerate(observed):
        expected = float(idx)
        if abs(entry["value"] - expected) > 1e-3:
            raise SystemExit(
                f"Counter mismatch at index {idx}: got {entry['value']} expected {expected}"
            )
    print(f"Verified {len(observed)} counter samples for param id {param_id}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Check monotonic counter parameter in log")
    parser.add_argument("--log", type=Path, required=True)
    parser.add_argument("--parameters", type=Path, default=SYSADMIN_ROOT / "build" / "parameters.toml")
    parser.add_argument("--param-name", default="testCounter")
    args = parser.parse_args()

    mapping = load_params(args.parameters)
    meta, entries = read_log(args.log)
    try:
        param_id = next(pid for pid, name in mapping.items() if name == args.param_name)
    except StopIteration:
        raise SystemExit(f"Parameter {args.param_name} not found in parameters file")
    verify_counter(entries, param_id)


if __name__ == "__main__":
    main()
