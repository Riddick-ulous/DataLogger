from __future__ import annotations

from typing import Mapping, Optional

from .models import CanMessageDefinition, CanSignalDefinition


class CanMessageLookup:
    def __init__(self, messages: list[CanMessageDefinition]):
        self.messages = list(messages)
        self._by_key = {
            (entry.network, entry.can_id, entry.extended, entry.fd_format): entry
            for entry in self.messages
        }
        self._by_name = {
            (entry.network, entry.name): entry
            for entry in self.messages
        }
        self._signals = {
            (entry.network, entry.name, signal.signal): signal
            for entry in self.messages
            for signal in entry.signals
        }

    def find(self, network: str, can_id: int, extended: bool, fd_format: bool) -> Optional[CanMessageDefinition]:
        return self._by_key.get((network, int(can_id), bool(extended), bool(fd_format)))

    def find_message(self, network: str, name: str) -> Optional[CanMessageDefinition]:
        return self._by_name.get((str(network), str(name)))

    def find_signal(self, network: str, message: str, signal: str) -> Optional[CanSignalDefinition]:
        return self._signals.get((str(network), str(message), str(signal)))


def build_message_lookup(signal_catalog: Mapping[str, object]) -> CanMessageLookup:
    messages: list[CanMessageDefinition] = []
    for message in signal_catalog.get("messages", []) or []:
        if not isinstance(message, Mapping):
            continue
        signals: list[CanSignalDefinition] = []
        for signal in message.get("signals", []) or []:
            if not isinstance(signal, Mapping):
                continue
            choices = {}
            for key, value in (signal.get("choices") or {}).items():
                try:
                    choices[int(key)] = str(value)
                except (TypeError, ValueError):
                    continue
            signals.append(
                CanSignalDefinition(
                    network=str(message.get("network", "can0")),
                    message=str(message.get("name", "")),
                    signal=str(signal.get("name", "")),
                    parameter=str(signal.get("parameter", signal.get("name", ""))),
                    start_bit=int(signal.get("start_bit", 0)),
                    bit_length=int(signal.get("bit_length", 0)),
                    byte_order=str(signal.get("byte_order", "little_endian")),
                    signed=bool(signal.get("signed", False)),
                    factor=float(signal.get("factor", 1.0)),
                    offset=float(signal.get("offset", 0.0)),
                    minimum=float(signal.get("min")) if signal.get("min") is not None else None,
                    maximum=float(signal.get("max")) if signal.get("max") is not None else None,
                    unit=str(signal.get("unit", "")),
                    timeout_ms=int(signal.get("timeout_ms")) if signal.get("timeout_ms") is not None else None,
                    choices=choices,
                    default_value=float(signal.get("default_value")) if signal.get("default_value") is not None else None,
                )
            )
        raw_can_id = message.get("can_id", "0")
        can_id = int(str(raw_can_id), 0) if isinstance(raw_can_id, str) else int(raw_can_id)
        messages.append(
            CanMessageDefinition(
                network=str(message.get("network", "can0")),
                name=str(message.get("name", "")),
                can_id=can_id,
                extended=bool(message.get("extended", False)),
                fd_format=bool(message.get("fd_format", False)),
                dlc=int(message.get("dlc", 0)),
                rx_observable=bool(message.get("rx_observable", False)),
                tx_capable=bool(message.get("tx_capable", False)),
                transmitter=str(message.get("transmitter", "")),
                receivers=[str(item) for item in (message.get("receivers", []) or [])],
                signals=signals,
            )
        )
    return CanMessageLookup(messages)
