from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from datalogger.config import LogConfiguration, ChannelDefinition
from datalogger.metadata import MetadataTable, VariableDescriptor


def _load_metadata(path: Path) -> MetadataTable:
    return MetadataTable.from_json_file(path)


def _merge_variables(
    tables: List[MetadataTable],
    *,
    conflict: str,
) -> List[VariableDescriptor]:
    merged: dict[str, VariableDescriptor] = {}
    for table in tables:
        for var in table.variables:
            identifier = var.identifier
            if identifier in merged:
                if conflict == "error":
                    raise ValueError(f"duplicate identifier '{identifier}' in metadata inputs")
                if conflict == "keep-first":
                    continue
                if conflict == "replace":
                    merged[identifier] = var
            else:
                merged[identifier] = var
    return list(merged.values())


def _write_logconfig(output: Path, base_name: str, variables: List[VariableDescriptor]) -> None:
    channels = [
        ChannelDefinition(
            channel_id=var.numeric_id,
            name=var.identifier,
            rate_hz=max(var.rate_hz, 1),
            dlc_bytes=var.storage_bytes,
            gain=var.gain,
            offset=var.offset,
            device=var.source_device,
            address=var.address,
            path=var.path,
        )
        for var in variables
    ]
    config = LogConfiguration(base_name=base_name, channels=channels)
    config.to_csv(output)


def _run_merge(args: argparse.Namespace) -> int:
    input_paths = [Path(arg) for arg in args.inputs]
    tables = [_load_metadata(path) for path in input_paths]
    variables = _merge_variables(tables, conflict=args.conflict)
    version = args.version or f"merge-{datetime.now(timezone.utc).isoformat()}"
    merged = MetadataTable(
        variables,
        version=version,
        device_id=args.device_id,
        device_role=args.device_role,
    )

    output_path = Path(args.output)
    merged.to_json_file(output_path)
    print(f"Merged metadata written to {output_path}")

    if args.logconfig:
        _write_logconfig(Path(args.logconfig), args.base_name, variables)
        print(f"Log configuration written to {args.logconfig}")

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="metadata-merge",
        description="Merge metadata tables from STM and Raspberry Pi exports.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    merge_p = sub.add_parser("merge", help="merge one or more metadata json files")
    merge_p.add_argument("inputs", nargs="+", help="metadata json files to merge")
    merge_p.add_argument("--output", required=True, help="output path for merged metadata json")
    merge_p.add_argument(
        "--version",
        help="explicit version string for merged metadata (default: timestamp)",
    )
    merge_p.add_argument(
        "--device-id",
        help="identifier to store in merged metadata device block",
    )
    merge_p.add_argument(
        "--device-role",
        help="role to store in merged metadata device block",
    )
    merge_p.add_argument(
        "--logconfig",
        help="optional path to write a logconfig.csv derived from the merged data",
    )
    merge_p.add_argument(
        "--base-name",
        default="session",
        help="base name for generated logconfig (default: session)",
    )
    merge_p.add_argument(
        "--conflict",
        choices=["error", "keep-first", "replace"],
        default="error",
        help="how to handle duplicate identifiers",
    )

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "merge":
        return _run_merge(args)

    parser.error("unknown command")
    return 2


if __name__ == "__main__":  # pragma: no cover - manual entry point
    raise SystemExit(main())
