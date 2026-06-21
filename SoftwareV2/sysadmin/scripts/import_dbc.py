#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from can_dbc_import import DbcImportError, import_dbc_into_project


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a DBC into a project and generate normalized CAN artefacts")
    parser.add_argument("--project-root", type=Path, required=True, help="Path to the target project root")
    parser.add_argument("--dbc", type=Path, required=True, help="Path to the source DBC file")
    parser.add_argument("--local-node", help="DBC node name representing the local DataLogger/Raspberry side")
    parser.add_argument("--json", action="store_true", help="Print machine-readable summary")
    args = parser.parse_args()

    try:
        result = import_dbc_into_project(args.project_root, args.dbc, args.local_node)
    except DbcImportError as exc:
        raise SystemExit(f"[error] {exc}")

    if args.json:
        print(json.dumps(result, indent=2))
        return

    print(f"DBC file        : {result['dbc_file']}")
    print(f"local_node      : {result['local_node']}")
    print(f"messages total  : {result['messages_total']}")
    print(f"signals total   : {result['signals_total']}")
    print(f"RX messages     : {result['rx_messages']}")
    print(f"TX messages     : {result['tx_messages']}")
    print(f"CAN FD messages : {result['can_fd_messages']}")
    print(f"ignored messages: {result['ignored_messages']}")
    print("artefacts:")
    for key, value in result["artefacts"].items():
        print(f"  {key}: {value}")
    warnings = result.get("warnings") or []
    print(f"warnings        : {len(warnings)}")
    for warning in warnings:
        print(f"  - {warning}")


if __name__ == "__main__":
    main()
