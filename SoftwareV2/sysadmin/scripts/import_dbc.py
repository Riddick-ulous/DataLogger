#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from can_dbc_import import (
    DbcImportError,
    import_dbc_into_project,
    list_dbc_files,
    rebuild_can_artifacts_from_registry,
    remove_dbc_from_project,
    set_dbc_enabled,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a DBC into a project and generate normalized CAN artefacts")
    parser.add_argument("--project-root", type=Path, required=True, help="Path to the target project root")
    parser.add_argument("--dbc", type=Path, help="Path to the source DBC file")
    parser.add_argument("--id", help="Stable DBC registry id for imports")
    parser.add_argument("--local-node", help="DBC node name representing the local DataLogger/Raspberry side")
    parser.add_argument("--list", action="store_true", help="List DBC registry entries for this project")
    parser.add_argument("--rebuild", action="store_true", help="Regenerate CAN artefacts from enabled registry entries")
    parser.add_argument("--enable", help="Enable a DBC registry entry and rebuild artefacts")
    parser.add_argument("--disable", help="Disable a DBC registry entry and rebuild artefacts")
    parser.add_argument("--remove", help="Remove a DBC registry entry and rebuild artefacts")
    parser.add_argument("--delete-file", action="store_true", help="Also delete the copied DBC when using --remove")
    parser.add_argument("--json", action="store_true", help="Print machine-readable summary")
    args = parser.parse_args()

    try:
        if args.list:
            result = list_dbc_files(args.project_root)
        elif args.rebuild:
            result = rebuild_can_artifacts_from_registry(args.project_root)
        elif args.enable:
            result = set_dbc_enabled(args.project_root, args.enable, True)
        elif args.disable:
            result = set_dbc_enabled(args.project_root, args.disable, False)
        elif args.remove:
            result = remove_dbc_from_project(args.project_root, args.remove, delete_file=args.delete_file)
        else:
            if not args.dbc:
                parser.error("--dbc is required unless --list/--rebuild/--enable/--disable/--remove is used")
            result = import_dbc_into_project(args.project_root, args.dbc, args.local_node, dbc_id=args.id)
    except DbcImportError as exc:
        raise SystemExit(f"[error] {exc}")

    if args.json:
        print(json.dumps(result, indent=2))
        return

    if args.list:
        entries = result.get("dbc_files") or []
        print(f"DBC registry: {result.get('registry')}")
        if result.get("legacy_can_artifacts"):
            print(
                f"Legacy CAN artefacts detected ({result.get('legacy_message_count', 0)} messages) "
                "but no DBC registry exists. Re-import the source DBC before using --rebuild."
            )
        if not entries:
            print("No DBCs registered.")
            return
        for entry in entries:
            state = "enabled" if entry.get("enabled", True) else "disabled"
            print(f"- {entry.get('id')} [{state}] {entry.get('path')} local_node={entry.get('local_node')} hash={entry.get('hash', '')[:12]}")
        return

    if args.rebuild or args.enable or args.disable or args.remove:
        print(f"enabled DBCs    : {result.get('enabled_dbc_files', 0)}")
        print(f"messages total  : {result.get('messages_total', 0)}")
        print(f"signals total   : {result.get('signals_total', 0)}")
        print("artefacts:")
        for key, value in (result.get("artefacts") or {}).items():
            print(f"  {key}: {value}")
        warnings = result.get("warnings") or []
        print(f"warnings        : {len(warnings)}")
        for warning in warnings:
            print(f"  - {warning}")
        return

    print(f"DBC file        : {result['dbc_file']}")
    print(f"DBC id          : {result['dbc_id']}")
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
