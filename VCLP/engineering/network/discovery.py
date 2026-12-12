"""Read-only, explicitly experimental loopback discovery datagrams."""

import asyncio
import json
import socket

from engineering.findsys.registry import manual_endpoint

PROBE = b"VCLP-SIL-DISCOVER/1"


class DiscoveryEndpoint(asyncio.DatagramProtocol):
    def __init__(self, identity):
        self.identity = identity

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, address):
        if data == PROBE:
            self.transport.sendto(json.dumps(self.identity()).encode(), address)


def probe(endpoint, *, timeout=1):
    address = manual_endpoint(*endpoint)
    if address[0] != "127.0.0.1":
        raise ValueError("experimental discovery requires IPv4 loopback")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.connect(address)
        sock.send(PROBE)
        response = sock.recv(4097)
    if len(response) > 4096:
        raise ValueError("discovery response exceeds host admission")
    return json.loads(response)
