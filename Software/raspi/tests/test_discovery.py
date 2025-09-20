from __future__ import annotations

import json
import socket

import pytest

from datalogger.discovery import BROADCAST_PORT, DiscoveryPacket, broadcast, listen


def test_discovery_packet_payload_roundtrip() -> None:
    packet = DiscoveryPacket(alias="demo", role="stm", port=1234, mac="aa:bb:cc")
    payload = packet.to_payload()
    assert payload.startswith(b"DLDISC")
    body = json.loads(payload[len(b"DLDISC"):].decode("utf-8"))
    assert body == {"alias": "demo", "role": "stm", "port": 1234, "mac": "aa:bb:cc"}


def test_discovery_broadcast_invokes_socket(monkeypatch: pytest.MonkeyPatch) -> None:
    sent_messages: list[tuple[bytes, tuple[str, int]]] = []

    class DummySocket:
        def __init__(self, *_args, **_kwargs):
            pass

        def setsockopt(self, *_args, **_kwargs) -> None:  # pragma: no cover - no behaviour
            pass

        def sendto(self, data: bytes, address: tuple[str, int]) -> None:
            sent_messages.append((data, address))

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(socket, "socket", lambda *args, **kwargs: DummySocket())

    packet = DiscoveryPacket(alias="demo", role="pi", port=4242, mac="11:22:33")
    broadcast(packet, interface="255.255.255.255")
    assert len(sent_messages) == 1
    data, addr = sent_messages[0]
    assert addr == ("255.255.255.255", BROADCAST_PORT)
    assert data.startswith(b"DLDISC")


def test_discovery_listen_yields_packets(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = DiscoveryPacket(alias="foo", role="pi", port=1111, mac="01:02:03").to_payload()

    class DummySocket:
        def __init__(self, *_args, **_kwargs):
            self._called = False

        def settimeout(self, _timeout: float) -> None:
            pass

        def bind(self, *_args, **_kwargs) -> None:
            pass

        def recvfrom(self, _size: int) -> tuple[bytes, tuple[str, int]]:
            if self._called:
                raise socket.timeout
            self._called = True
            return payload, ("127.0.0.1", BROADCAST_PORT)

        def close(self) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(socket, "socket", lambda *args, **kwargs: DummySocket())

    packets = list(listen(timeout=0.1))
    assert len(packets) == 1
    assert packets[0].alias == "foo"
    assert packets[0].role == "pi"
