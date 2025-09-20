from __future__ import annotations

import json
import socket
from dataclasses import dataclass
from typing import Iterable


BROADCAST_PORT = 39401
MAGIC = b"DLDISC"


@dataclass
class DiscoveryPacket:
    alias: str
    role: str
    port: int
    mac: str

    def to_payload(self) -> bytes:
        body = json.dumps({
            "alias": self.alias,
            "role": self.role,
            "port": self.port,
            "mac": self.mac,
        }).encode("utf-8")
        return MAGIC + body


def broadcast(packet: DiscoveryPacket, *, interface: str = "255.255.255.255") -> None:
    payload = packet.to_payload()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(payload, (interface, BROADCAST_PORT))


def listen(timeout: float = 1.0) -> Iterable[DiscoveryPacket]:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.bind(("", BROADCAST_PORT))
        try:
            while True:
                data, _ = sock.recvfrom(4096)
                if not data.startswith(MAGIC):
                    continue
                body = json.loads(data[len(MAGIC):].decode("utf-8"))
                yield DiscoveryPacket(**body)
        except socket.timeout:
            return
