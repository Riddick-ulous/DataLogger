from __future__ import annotations

from typing import List

import pytest

from datalogger.discovery import DiscoveryPacket
from datalogger.tools import device_listener


def test_device_listener_listen_once(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    packets = [
        DiscoveryPacket(alias="demo", role="pi", port=1111, mac="aa:bb:cc"),
        DiscoveryPacket(alias="stm", role="stm", port=2222, mac="dd:ee:ff"),
    ]

    def fake_listen(timeout: float):  # pragma: no cover - glue
        assert timeout == 1.0
        for pkt in packets:
            yield pkt

    monkeypatch.setattr(device_listener, "discovery_listen", fake_listen)

    exit_code = device_listener.main(["listen", "--timeout", "1.0", "--max-iterations", "1"])
    assert exit_code == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 2
    assert "alias=demo" in out[0]
    assert "alias=stm" in out[1]


def test_device_listener_listen_repeat(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    calls: List[float] = []

    def fake_listen(timeout: float):
        calls.append(timeout)
        # first iteration: yield nothing, second iteration: yield one packet
        if len(calls) == 1:
            if False:
                yield  # pragma: no cover
            return
        yield DiscoveryPacket(alias="demo", role="pi", port=1111, mac="aa:bb:cc")

    monkeypatch.setattr(device_listener, "discovery_listen", fake_listen)

    exit_code = device_listener.main(["listen", "--timeout", "0.5", "--repeat", "--quiet", "--max-iterations", "2"])
    assert exit_code == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert len(out) == 1
    assert "alias=demo" in out[0]
    assert calls == [0.5, 0.5]


def test_device_listener_broadcast(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    sent = []

    def fake_broadcast(packet: DiscoveryPacket, interface: str):  # pragma: no cover
        sent.append((packet, interface))

    monkeypatch.setattr(device_listener, "discovery_broadcast", fake_broadcast)

    exit_code = device_listener.main([
        "broadcast",
        "demo",
        "pi",
        "1234",
        "de:ad:be:ef",
        "--interface",
        "192.168.1.255",
        "--count",
        "2",
        "--interval",
        "0.0",
    ])
    assert exit_code == 0
    assert len(sent) == 2
    assert sent[0][0].alias == "demo"
    assert sent[0][1] == "192.168.1.255"
    out = capsys.readouterr().out.strip().splitlines()
    assert "Sent discovery packet 2/2" in out[-1]

