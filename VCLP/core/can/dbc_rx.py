"""Compile the supported scalar DBC RX subset to a generated route definition."""
from dataclasses import dataclass
import math
import re


@dataclass(frozen=True)
class Field:
    start: int
    width: int
    motorola: bool
    signed: bool
    factor: float
    offset: float
    role: str


SIGNAL = re.compile(
    r"SG_\s+(\w+)(?:\s+(M|m\d+))?\s*:\s*(\d+)\|(\d+)@([01])([+-])"
    r"\s*\(([^,]+),([^)]*)\)\s*\[([^]]+)\]\s*\"[^\"]*\"\s*\S.*"
)


def compile_message(source, message):
    """Parse the shared bounded DBC message subset."""
    active = None
    selected = None
    fields, limits = {}, {}
    for original in source.splitlines():
        line = original.strip()
        if line.startswith("BO_ "):
            if active == message:
                break
            match = re.fullmatch(r"BO_\s+(\d+)\s+(\w+)\s*:\s*(\d+)\s+\w+", line)
            if not match:
                raise ValueError("invalid DBC message declaration")
            identifier, active, length = match.groups()
            if active == message:
                selected = (int(identifier), int(length))
        if line.startswith("SG_MUL_VAL_"):
            raise ValueError("extended multiplexing is outside the scalar RX subset")
        if active != message or not line.startswith("SG_ "):
            continue
        item = SIGNAL.fullmatch(line)
        if not item:
            raise ValueError("unsupported DBC signal declaration")
        name, role, start, width, order, sign, factor, offset, bounds = item.groups()
        field = Field(int(start), int(width), order == "0", sign == "-",
                      float(factor), float(offset), role or "")
        if name in fields or not 1 <= field.width <= 64 or not (
                math.isfinite(field.factor) and math.isfinite(field.offset)):
            raise ValueError("invalid or duplicate DBC field")
        bit = field.start
        for _ in range(field.width):
            if not 0 <= bit < selected[1] * 8:
                raise ValueError("DBC field crosses payload boundary")
            bit = ((bit - 1) if bit % 8 else (bit + 15)) if field.motorola else bit + 1
        fields[name] = field
        limits[name] = bounds
    if not selected or not fields:
        raise ValueError("DBC message not found")
    identifier, length = selected
    if not 0 <= identifier <= 0xffffffff or not 0 <= length <= 64:
        raise ValueError("DBC message outside CAN bounds")
    return identifier, length, fields, limits


def compile_rx_signal(source, message, signal, *, fd=None):
    """Select one scalar with an exact Classic or FD wire profile."""
    from core.can.frame import CanFrame, DLC_LENGTHS

    identifier, length, fields, _ = compile_message(source, message)
    if signal not in fields:
        raise ValueError("DBC route not found")
    if length not in DLC_LENGTHS:
        raise ValueError("DBC length does not match an admitted DLC")
    frame = CanFrame(identifier & 0x7fffffff, bytes(length), DLC_LENGTHS.index(length),
                     extended=bool(identifier & 0x80000000), fd=length > 8 if fd is None else fd)
    value = fields[signal]
    selectors = [field for field in fields.values() if field.role == "M"]
    if value.role == "M" or (value.role and
            (len(selectors) != 1 or selectors[0].signed or
             int(value.role[1:]) >= 1 << selectors[0].width)):
        raise ValueError("invalid DBC multiplexer")
    return frame, selectors[0] if value.role else None, value


def compile_route(source, message, signal):
    """Select one standard DLC8 RX scalar for the legacy Host fixture."""
    frame, selector, field = compile_rx_signal(source, message, signal, fd=False)
    if frame.extended or frame.dlc != 8:
        raise ValueError("this generator supports standard DLC8 destinations")
    return frame.identifier, selector, field
