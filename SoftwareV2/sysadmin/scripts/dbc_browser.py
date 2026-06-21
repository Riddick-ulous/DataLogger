#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

SCRIPT_ROOT = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_ROOT.parent.parent
if str(SCRIPT_ROOT) not in sys.path:
    sys.path.append(str(SCRIPT_ROOT))

from can_dbc_import import (  # type: ignore
    DbcImportError,
    import_dbc_into_project,
    list_dbc_files,
    rebuild_can_artifacts_from_registry,
    remove_dbc_from_project,
    set_dbc_enabled,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Browse and manage project DBC registry entries")
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--list", action="store_true", help="List registered DBC files")
    parser.add_argument("--details", help="Show details for one DBC id")
    parser.add_argument("--import", dest="import_path", type=Path, help="Import a DBC into the project")
    parser.add_argument("--local-node", help="Local node for --import")
    parser.add_argument("--id", help="Stable registry id for --import")
    parser.add_argument("--enable", help="Enable one DBC id and rebuild")
    parser.add_argument("--disable", help="Disable one DBC id and rebuild")
    parser.add_argument("--remove", help="Remove one DBC id and rebuild")
    parser.add_argument("--delete-file", action="store_true", help="Delete copied DBC when removing")
    parser.add_argument("--rebuild", action="store_true", help="Rebuild generated CAN artefacts from registry")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    try:
        result = _run(args)
    except DbcImportError as exc:
        raise SystemExit(f"[error] {exc}")
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        _print_result(result)


def _run(args) -> dict:
    if args.import_path:
        return {"action": "import", **import_dbc_into_project(args.project_root, args.import_path, args.local_node, dbc_id=args.id)}
    if args.enable:
        return {"action": "enable", **set_dbc_enabled(args.project_root, args.enable, True)}
    if args.disable:
        return {"action": "disable", **set_dbc_enabled(args.project_root, args.disable, False)}
    if args.remove:
        return {"action": "remove", **remove_dbc_from_project(args.project_root, args.remove, delete_file=args.delete_file)}
    if args.rebuild:
        return {"action": "rebuild", **rebuild_can_artifacts_from_registry(args.project_root)}
    if args.details:
        registry = list_dbc_files(args.project_root)
        for entry in registry.get("dbc_files", []) or []:
            if str(entry.get("id")) == str(args.details):
                return {"action": "details", "registry": registry.get("registry"), "dbc": entry}
        raise DbcImportError(f"DBC registry entry not found: {args.details}")
    return {"action": "list", **list_dbc_files(args.project_root)}


def _print_result(result: dict) -> None:
    action = result.get("action", "list")
    if action == "list":
        print(f"DBC registry: {result.get('registry')}")
        if result.get("legacy_can_artifacts"):
            print(
                f"Legacy CAN artefacts detected ({result.get('legacy_message_count', 0)} messages). "
                "Re-import the source DBC before rebuild."
            )
        entries = result.get("dbc_files") or []
        if not entries:
            print("No DBCs registered.")
            return
        for entry in entries:
            state = "enabled" if entry.get("enabled", True) else "disabled"
            print(f"- {entry.get('id')} [{state}] {entry.get('path')} local_node={entry.get('local_node')}")
        return
    if action == "details":
        entry = result.get("dbc") or {}
        print(f"DBC id      : {entry.get('id')}")
        print(f"state       : {'enabled' if entry.get('enabled', True) else 'disabled'}")
        print(f"path        : {entry.get('path')}")
        print(f"local_node  : {entry.get('local_node')}")
        print(f"hash        : {entry.get('hash')}")
        print(f"messages    : {entry.get('messages_total', 0)}")
        print(f"signals     : {entry.get('signals_total', 0)}")
        for warning in entry.get("warnings", []) or []:
            print(f"warning     : {warning}")
        return
    print(f"action          : {action}")
    for key in ("dbc_id", "enabled_dbc_files", "messages_total", "signals_total", "rx_messages", "tx_messages", "can_fd_messages"):
        if key in result:
            print(f"{key:16}: {result.get(key)}")
    for key, value in (result.get("artefacts") or {}).items():
        print(f"artefact {key}: {value}")
    for warning in result.get("warnings", []) or []:
        print(f"warning         : {warning}")


if __name__ == "__main__":
    main()

