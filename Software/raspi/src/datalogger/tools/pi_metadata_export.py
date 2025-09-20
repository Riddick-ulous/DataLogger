from __future__ import annotations

import argparse
from pathlib import Path
from typing import List, Optional

from datalogger.config import LogConfiguration
from datalogger.metadata import MetadataTable
from datalogger.pi.registry import (
    PI_DEVICE_ID,
    PI_DEVICE_ROLE,
    PI_METADATA_VERSION,
    iter_variables,
)
from datalogger.pi.userspace import initialize_default_userspace


def _build_metadata(version: Optional[str]) -> MetadataTable:
    initialize_default_userspace()
    descriptors = list(iter_variables())
    return MetadataTable(
        descriptors,
        version=version or PI_METADATA_VERSION,
        device_id=PI_DEVICE_ID,
        device_role=PI_DEVICE_ROLE,
    )


def _write_outputs(
    table: MetadataTable,
    json_path: Path,
    logconfig_path: Optional[Path],
    base_name: str,
) -> None:
    table.to_json_file(json_path)
    if logconfig_path is not None:
        config = LogConfiguration.from_metadata(base_name, table.variables)
        config.to_csv(logconfig_path)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pi-metadata-export",
        description="Generate Raspberry Pi metadata export",
    )
    parser.add_argument(
        "--output",
        default="pi_metadata.json",
        help="destination for metadata JSON file (default: pi_metadata.json)",
    )
    parser.add_argument(
        "--logconfig",
        help="optional path to write a matching logconfig.csv",
    )
    parser.add_argument(
        "--base-name",
        default="session",
        help="base name for generated log configuration (default: session)",
    )
    parser.add_argument(
        "--version",
        help="override metadata version string",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    table = _build_metadata(args.version)
    output = Path(args.output)
    logconfig = Path(args.logconfig) if args.logconfig else None
    _write_outputs(table, output, logconfig, args.base_name)
    print(f"Metadata written to {output}")
    if logconfig is not None:
        print(f"Log configuration written to {logconfig}")
    return 0


if __name__ == "__main__":  # pragma: no cover - manual execution
    raise SystemExit(main())
