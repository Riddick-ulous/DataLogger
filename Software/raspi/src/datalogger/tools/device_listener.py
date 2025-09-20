from __future__ import annotations

import argparse
import sys
import time
from typing import List, Optional

from datalogger.discovery import (
    BROADCAST_PORT,
    DiscoveryPacket,
    broadcast as discovery_broadcast,
    listen as discovery_listen,
)


def _format_packet(packet: DiscoveryPacket) -> str:
    return (
        f"alias={packet.alias} role={packet.role} port={packet.port} mac={packet.mac}"
    )


def _run_listen(
    timeout: float,
    repeat: bool,
    quiet: bool,
    max_iterations: Optional[int],
) -> int:
    iteration = 0
    while True:
        packets: List[DiscoveryPacket] = list(discovery_listen(timeout=timeout))
        if packets:
            for packet in packets:
                print(_format_packet(packet))
        elif not quiet:
            print("No devices discovered")

        iteration += 1
        if not repeat:
            break
        if max_iterations is not None and iteration >= max_iterations:
            break
    return 0


def _run_broadcast(
    alias: str,
    role: str,
    port: int,
    mac: str,
    interface: str,
    count: int,
    interval: float,
) -> int:
    packet = DiscoveryPacket(alias=alias, role=role, port=port, mac=mac)
    for idx in range(count):
        try:
            discovery_broadcast(packet, interface=interface)
            print(f"Sent discovery packet {idx + 1}/{count} -> {interface}:{BROADCAST_PORT}")
        except OSError as exc:
            print(f"Failed to send discovery packet: {exc}", file=sys.stderr)
            return 1
        if idx + 1 < count:
            time.sleep(interval)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="device-listener",
        description="Listen for VCU discovery broadcasts or send test packets.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    listen_p = sub.add_parser("listen", help="listen for discovery packets")
    listen_p.add_argument("--timeout", type=float, default=2.0, help="listen timeout in seconds")
    listen_p.add_argument(
        "--repeat",
        action="store_true",
        help="keep listening after each timeout",
    )
    listen_p.add_argument(
        "--quiet",
        action="store_true",
        help="suppress 'no devices' messages when nothing is discovered",
    )
    listen_p.add_argument(
        "--max-iterations",
        type=int,
        default=None,
        help=argparse.SUPPRESS,
    )

    send_p = sub.add_parser("broadcast", help="send a discovery packet")
    send_p.add_argument("alias", help="device alias to advertise")
    send_p.add_argument("role", help="device role, e.g. 'pi' or 'stm'")
    send_p.add_argument("port", type=int, help="service port the device exposes")
    send_p.add_argument("mac", help="MAC address to include")
    send_p.add_argument(
        "--interface",
        default="255.255.255.255",
        help="broadcast address to target",
    )
    send_p.add_argument(
        "--count",
        type=int,
        default=1,
        help="number of packets to send",
    )
    send_p.add_argument(
        "--interval",
        type=float,
        default=1.0,
        help="delay between packets when --count > 1",
    )

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "listen":
        return _run_listen(
            timeout=args.timeout,
            repeat=args.repeat,
            quiet=args.quiet,
            max_iterations=args.max_iterations,
        )
    if args.command == "broadcast":
        return _run_broadcast(
            alias=args.alias,
            role=args.role,
            port=args.port,
            mac=args.mac,
            interface=args.interface,
            count=args.count,
            interval=args.interval,
        )
    parser.error("unknown command")
    return 2


if __name__ == "__main__":  # pragma: no cover - manual entry point
    sys.exit(main())
