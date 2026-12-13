"""Host TX encoder for the shared DBC Intel/Motorola single-mux subset."""
from dataclasses import dataclass
from fractions import Fraction
from math import isfinite

from core.can.dbc_rx import compile_message
from core.can.frame import CanFrame, DLC_LENGTHS


def _positions(field):
    bit = field.start
    points = []
    for _ in range(field.width):
        points.append(bit)
        bit = (bit - 1 if bit % 8 else bit + 15) if field.motorola else bit + 1
    return tuple(reversed(points)) if field.motorola else tuple(points)


@dataclass(frozen=True)
class TxField:
    name: str
    bits: tuple
    signed: bool
    factor: Fraction
    offset: Fraction
    selector: int | None
    minimum: Fraction
    maximum: Fraction

    def raw(self, value):
        if (type(value) not in (int, float) or (type(value) is float and not isfinite(value))
                or (type(value) is int and value.bit_length() > 1024)):
            raise ValueError(f'{self.name}: finite scalar required')
        physical = Fraction(str(value))
        if not self.minimum <= physical <= self.maximum:
            raise ValueError(f'{self.name}: value outside the declared DBC range')
        number = (physical - self.offset) / self.factor
        bound = 1 << (len(self.bits) - int(self.signed))
        if number.denominator != 1 or not (-bound if self.signed else 0) <= number < bound:
            raise ValueError(f'{self.name}: value is not representable by the DBC field')
        return int(number) & ((1 << len(self.bits)) - 1)


@dataclass(frozen=True)
class TxMessage:
    identifier: int
    length: int
    extended: bool
    fd: bool
    brs: bool
    mux: TxField | None
    fields: tuple

    def encode(self, values):
        if not isinstance(values, dict) or (self.mux and self.mux.name not in values):
            raise ValueError('Explicit DBC field values required')
        selected = self.mux.raw(values[self.mux.name]) if self.mux else None
        active = [field for field in self.fields if field.selector is None or field.selector == selected]
        if values.keys() != {field.name for field in active}:
            raise ValueError('DBC TX values do not match the selected mux layout')
        payload = 0
        for field in active:
            raw = field.raw(values[field.name])
            for index, bit in enumerate(field.bits):
                payload |= ((raw >> index) & 1) << bit
        return CanFrame(self.identifier, payload.to_bytes(self.length, 'little'),
                        DLC_LENGTHS.index(self.length), self.extended, self.fd, self.brs)


def compile_tx(source, message, *, fd=False, brs=False):
    if any(line.lstrip().startswith('SG_MUL_VAL_') for line in source.splitlines()):
        raise ValueError('Extended multiplexing is outside the scalar TX subset')
    identifier, length, definitions, bounds = compile_message(source, message)
    extended = bool(identifier & 0x80000000)
    identifier &= 0x7fffffff
    if length not in DLC_LENGTHS or (not fd and length > 8):
        raise ValueError('DBC length does not match an admitted DLC')
    CanFrame(identifier, bytes(length), DLC_LENGTHS.index(length), extended, fd, brs)
    mux = None
    fields = []
    for name, field in definitions.items():
        if not field.factor:
            raise ValueError('Noninvertible DBC TX factor')
        selector = int(field.role[1:]) if field.role.startswith('m') else None
        try:
            minimum, maximum = map(Fraction, bounds[name].split('|'))
        except (ValueError, ZeroDivisionError) as error:
            raise ValueError('Invalid DBC TX range') from error
        if maximum < minimum:
            raise ValueError('Inverted DBC TX range')
        entry = TxField(name, _positions(field), field.signed, Fraction(str(field.factor)),
                        Fraction(str(field.offset)), selector, minimum, maximum)
        if field.role == 'M':
            if mux is not None or entry.signed:
                raise ValueError('Invalid TX multiplexer')
            mux = entry
        for other in fields:
            can_coexist = selector is None or other.selector is None or selector == other.selector
            if can_coexist and not set(entry.bits).isdisjoint(other.bits):
                raise ValueError('Overlapping fields in a TX mux branch')
        fields.append(entry)
    if any(field.selector is not None and (mux is None or field.selector >= 1 << len(mux.bits))
           for field in fields):
        raise ValueError('Unadmitted TX mux branch')
    return TxMessage(identifier, length, extended, fd, brs, mux, tuple(fields))
