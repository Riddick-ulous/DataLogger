from __future__ import annotations

from typing import List

from spi_comm.can_types import CanFrame

from .models import CanMessageDefinition, CanSignalDefinition, DecodedCanSignal


def decode_can_frame(frame: CanFrame, message: CanMessageDefinition, *, timestamp: float) -> List[DecodedCanSignal]:
    decoded: list[DecodedCanSignal] = []
    for signal in message.signals:
        try:
            raw_value = _extract_signal(frame.data, signal)
            value = (raw_value * signal.factor) + signal.offset
            quality = "valid"
            valid = True
            if signal.minimum is not None and value < signal.minimum:
                quality = "out_of_range"
                valid = False
            if signal.maximum is not None and value > signal.maximum:
                quality = "out_of_range"
                valid = False
            decoded.append(
                DecodedCanSignal(
                    parameter=signal.parameter,
                    value=float(value),
                    unit=signal.unit,
                    valid=valid,
                    source="stm32_can",
                    timestamp=timestamp,
                    raw_can_id=frame.can_id,
                    raw_message_name=message.name,
                    raw_signal_name=signal.signal,
                    quality=quality,
                    timeout_ms=signal.timeout_ms,
                )
            )
        except Exception as exc:
            decoded.append(
                DecodedCanSignal(
                    parameter=signal.parameter,
                    value=None,
                    unit=signal.unit,
                    valid=False,
                    source="stm32_can",
                    timestamp=timestamp,
                    raw_can_id=frame.can_id,
                    raw_message_name=message.name,
                    raw_signal_name=signal.signal,
                    quality="invalid",
                    timeout_ms=signal.timeout_ms,
                    decode_error=str(exc),
                )
            )
    return decoded


def _extract_signal(payload: bytes, signal: CanSignalDefinition) -> int:
    if signal.bit_length <= 0:
        raise ValueError("bit_length must be > 0")
    if signal.byte_order == "little_endian":
        end_bit = signal.start_bit + signal.bit_length
        if end_bit > (len(payload) * 8):
            raise ValueError("payload too short for little-endian signal")
        raw = int.from_bytes(payload, byteorder="little", signed=False)
        value = (raw >> signal.start_bit) & ((1 << signal.bit_length) - 1)
    else:
        positions = _motorola_positions(signal.start_bit, signal.bit_length)
        if any(pos < 0 or pos >= (len(payload) * 8) for pos in positions):
            raise ValueError("payload too short for big-endian signal")
        value = 0
        for pos in positions:
            byte_index = pos // 8
            bit_index = pos % 8
            bit = (payload[byte_index] >> bit_index) & 0x01
            value = (value << 1) | bit
    if signal.signed and signal.bit_length > 0:
        sign_bit = 1 << (signal.bit_length - 1)
        if value & sign_bit:
            value -= 1 << signal.bit_length
    return int(value)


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
