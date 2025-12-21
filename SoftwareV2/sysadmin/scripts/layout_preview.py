#!/usr/bin/env python3
from __future__ import annotations

import argparse
from pathlib import Path
import sys

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sysadmin.live.layout_runtime import LayoutManager  # type: ignore


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview SysAdmin layout pages.")
    parser.add_argument("--layout-id", help="Layout identifier as defined in sysadmin/layouts/layout_manager.toml")
    parser.add_argument("--layout-file", type=Path, help="Explicit path to layout.toml")
    parser.add_argument("--page", help="Page ID to preview (defaults to layout's default page)")
    parser.add_argument("--dynamic-table", type=Path, help="Optional path to write the computed dynamic table TOML")
    args = parser.parse_args()

    manager = LayoutManager(layout_id=args.layout_id, layout_file=args.layout_file)
    if args.layout_file:
        print(f"[info] loaded layout from {args.layout_file}")
    else:
        print(f"[info] loaded layout '{manager.layout.layout_id}'")
    print("Available pages:", ", ".join(manager.list_pages()))
    print()

    print(manager.describe_page(args.page))

    if args.dynamic_table:
        artifact = manager.build_dynamic_table(args.page)
        artifact.write(args.dynamic_table)
        print(f"\n[info] dynamic table written to {args.dynamic_table}")
    else:
        artifact = manager.build_dynamic_table(args.page)
        print("\nDynamic table entries:")
        for entry in artifact.entries:
            print(f"  - {entry['parameter']} @ {entry.get('rate_hz', 'auto')} Hz")


if __name__ == "__main__":
    main()
