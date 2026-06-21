#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))

from sysadmin.core.channel_catalog import Channel, load_channel_catalog


def main() -> None:
    parser = argparse.ArgumentParser(description="Browse project channels from normalized artefacts")
    parser.add_argument("--project-root", type=Path, required=True)
    parser.add_argument("--list", action="store_true", help="List channels")
    parser.add_argument("--source", help="Filter by source, e.g. stm32_can")
    parser.add_argument("--category", help="Filter by category substring, e.g. CAN")
    parser.add_argument("--rx", action="store_true", help="Only RX-observable channels")
    parser.add_argument("--tx", action="store_true", help="Only TX-capable channels")
    parser.add_argument("--writable", action="store_true", help="Only writable channels")
    parser.add_argument("--readable", action="store_true", help="Only readable channels")
    parser.add_argument("--search", help="Search in id/name/message/signal")
    parser.add_argument("--network", help="Filter by CAN network")
    parser.add_argument("--dbc-id", help="Filter by DBC registry/catalog id")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    catalog = load_channel_catalog(args.project_root)
    channels = catalog.filter(
        source=args.source,
        category=args.category,
        rx=args.rx,
        tx=args.tx,
        writable=args.writable,
        readable=args.readable,
        search=args.search,
        network=args.network,
        dbc_id=args.dbc_id,
    )
    payload = {
        "project_root": str(args.project_root),
        "warnings": catalog.warnings,
        "channels": [channel.to_dict() for channel in channels],
    }
    if args.json:
        print(json.dumps(payload, indent=2))
        return
    _print_channels(channels, catalog.warnings)


def _print_channels(channels: list[Channel], warnings: list[str]) -> None:
    for warning in warnings:
        print(f"warning: {warning}")
    if not channels:
        print("No channels matched.")
        return
    header = f"{'channel_id':52} {'category':18} {'source':16} {'R':1} {'W':1} {'TXEN':4} {'widget':8} unit"
    print(header)
    print("-" * len(header))
    for channel in channels:
        print(
            f"{channel.channel_id[:52]:52} "
            f"{channel.category[:18]:18} "
            f"{channel.source[:16]:16} "
            f"{'Y' if channel.readable else '-':1} "
            f"{'Y' if channel.writable else '-':1} "
            f"{'Y' if channel.tx_enabled else '-':4} "
            f"{channel.default_widget_type[:8]:8} "
            f"{channel.unit}"
        )
        for warning in channel.warnings:
            print(f"  warning: {warning}")


if __name__ == "__main__":
    main()

