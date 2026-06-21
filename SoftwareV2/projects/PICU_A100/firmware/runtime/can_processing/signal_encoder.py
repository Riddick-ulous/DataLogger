from __future__ import annotations

from typing import Mapping

from spi_comm.can_types import CanFrame, CanValidationError, dlc_to_payload_length

from .models import CanMessageDefinition, CanSignalDefinition


class CanSignalEncodeError(ValueError):
    """Raised when a physical signal value can not be encoded into a CAN frame."""


def build_message_payload(
    message: CanMessageDefinition,
    signal_values: Mapping[str, float],
    *,
    initial_payload: bytes | None = None,
) -> bytes:
    expected_length = dlc_to_payload_length(message.dlc, fd_format=message.fd_format)
    if initial_payload is None:
        payload = bytearray(expected_length)
    else:
        payload = bytearray(initial_payload)
        if len(payload) < expected_length:
            raise CanSignalEncodeError("payload too short for message DLC")
        if len(payload) > expected_length:
            payload = payload[:expected_length]
    for signal in message.signals:
        if signal.signal not in signal_values:
            continue
        _insert_signal(payload, signal, float(signal_values[signal.signal]))
    return bytes(payload)


def build_message_frame(
    message: CanMessageDefinition,
    signal_values: Mapping[str, float],
    *,
    initial_payload: bytes | None = None,
    channel: str = "",
    direction: str = "",
) -> CanFrame:
    payload = build_message_payload(message, signal_values, initial_payload=initial_payload)
    return CanFrame(
        can_id=message.can_id,
        data=payload,
        extended=message.extended,
        fd_format=message.fd_format,
        dlc=message.dlc,
        channel=channel,
        direction=direction,
    )


def _insert_signal(payload: bytearray, signal: CanSignalDefinition, physical_value: float) -> None:
    if signal.bit_length <= 0:
        raise CanSignalEncodeError("bit_length must be > 0")
    if signal.minimum is not None and physical_value < signal.minimum:
        raise CanSignalEncodeError(f"value below minimum for {signal.signal}")
    if signal.maximum is not None and physical_value > signal.maximum:
        raise CanSignalEncodeError(f"value above maximum for {signal.signal}")
    raw_value = _physical_to_raw(signal, physical_value)
    if signal.choices and raw_value not in signal.choices:
        raise CanSignalEncodeError(f"value not in choices for {signal.signal}")
    _validate_raw_range(signal, raw_value)
    if signal.byte_order == "little_endian":
        end_bit = signal.start_bit + signal.bit_length
        if end_bit > len(payload) * 8:
            raise CanSignalEncodeError("payload too short for little-endian signal")
        current = int.from_bytes(payload, byteorder="little", signed=False)
        mask = ((1 << signal.bit_length) - 1) << signal.start_bit
        encoded = _normalize_twos_complement(signal, raw_value)
        current = (current & ~mask) | ((encoded << signal.start_bit) & mask)
        payload[:] = current.to_bytes(len(payload), byteorder="little", signed=False)
        return
    if signal.byte_order == "big_endian":
        positions = _motorola_positions(signal.start_bit, signal.bit_length)
        if any(pos < 0 or pos >= len(payload) * 8 for pos in positions):
            raise CanSignalEncodeError("payload too short for big-endian signal")
        encoded = _normalize_twos_complement(signal, raw_value)
        for offset, bit_pos in enumerate(positions):
            bit = (encoded >> (signal.bit_length - 1 - offset)) & 0x01
            byte_index = bit_pos // 8
            bit_index = bit_pos % 8
            if bit:
                payload[byte_index] |= 1 << bit_index
            else:
                payload[byte_index] &= ~(1 << bit_index)
        return
    raise CanSignalEncodeError(f"unsupported byte_order {signal.byte_order}")


def _physical_to_raw(signal: CanSignalDefinition, value: float) -> int:
    if signal.factor == 0:
        raise CanSignalEncodeError(f"factor must not be zero for {signal.signal}")
    raw = round((float(value) - signal.offset) / signal.factor)
    return int(raw)


def _validate_raw_range(signal: CanSignalDefinition, raw_value: int) -> None:
    if signal.signed:
        min_raw = -(1 << (signal.bit_length - 1))
        max_raw = (1 << (signal.bit_length - 1)) - 1
    else:
        min_raw = 0
        max_raw = (1 << signal.bit_length) - 1
    if raw_value < min_raw or raw_value > max_raw:
        raise CanSignalEncodeError(f"value not encodable in {signal.bit_length} bits for {signal.signal}")


def _normalize_twos_complement(signal: CanSignalDefinition, raw_value: int) -> int:
    if signal.signed and raw_value < 0:
        return (1 << signal.bit_length) + raw_value
    return raw_value


def _motorola_positions(start_bit: int, bit_length: int) -> list[int]:
    positions: list[int] = []
    current = int(start_bit)
    for _ in range(int(bit_length)):
        positions.append(current)
        if current % 8 == 0:
            current += 15
        else:
            current -= 1
    return positions
