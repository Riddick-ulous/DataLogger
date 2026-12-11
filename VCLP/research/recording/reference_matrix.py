"""Generate representative reference-writer files and reconcile every byte."""
import argparse
from dataclasses import replace
from itertools import product
import json
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from audit_mdf4 import audit
from services.mdf.committed import Observation, write_committed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False)
    cases = []
    for (kind, width, fmt), revision, group, mixed, cycles in product(
            ((1, 1, "<B"), (3, 2, "<H"), (9, 4, "<f"), (10, 8, "<d"), (7, 8, "<Q")),
            (False, True), (1, 16), (False, True), (8, 128)):
        sample = Observation(bytes.fromhex("01" * 16), 1, 0, 9, 10, 1, 1, 0, 3,
                             0, 0, 0, 0, 1, 0, 1, kind, b"r" * 32 if revision else b"")
        names = {slot: f"Sample.{slot}" for slot in range(16)}
        rows = [replace(sample, slot=slot, core=slot % 2 if mixed else 0,
                        dispatch_ns=tick * 500_000 + (slot * 10 if mixed else 0),
                        source_ns=tick * 500_000 - (slot * 10 if mixed else 0) + 200,
                        source_seq=tick + slot if mixed else tick, commit=tick + 1,
                        release=tick + 1, bits=int.from_bytes(
                            struct.pack(fmt, (tick + slot) % 256), "little"))
                for tick in range(cycles) for slot in names]
        path = args.out / f"t{kind}-w{width}-r{int(revision)}-g{group}-m{int(mixed)}-n{cycles}.mf4"
        timing = {}
        write_committed(path, rows, names, group_channels=group, timings=timing)
        data = audit(path)
        assert not data["unexplained_bytes"] and data["user_values"] == len(rows)
        assert sum(data["fixed_layout_bits"].values()) // 8 == data["physical_data"]["data_block_payloads"]
        cases.append(dict(data, width=width, scalar_type=kind, revision=revision, mixed=mixed, cycles=cycles,
                          grouping=group, bytes_per_value=data["bytes"] / len(rows), timing=timing))
    (args.out / "matrix.json").write_text(json.dumps(cases, indent=2) + chr(10))


if __name__ == "__main__":
    main()
