"""Bounded host reference codec for ICD-04 fixed-size RT datagrams."""

from dataclasses import dataclass
from struct import error as StructError

from contracts.wire.format import EXT, FAST32, HEADER, MAX_PAYLOAD, Header, PacketType

SCALARS = {1: 8, 2: 8, 3: 16, 4: 16, 5: 32, 6: 32, 7: 64, 8: 64,
           9: 32, 10: 64, 11: 8, 12: 32}


def _crc_table():
    table = []
    for value in range(256):
        for _ in range(8):
            value = (value >> 1) ^ (0x82F63B78 if value & 1 else 0)
        table.append(value)
    return tuple(table)


CRC_TABLE = _crc_table()


def crc32c(data):
    crc = 0xffffffff
    for byte in data:
        crc = (crc >> 8) ^ CRC_TABLE[(crc ^ byte) & 0xff]
    return crc ^ 0xffffffff


@dataclass(frozen=True)
class Session:
    source: int
    destination: int
    stream: int
    generation: int
    boot: int
    epoch: int


def _layout(kind):
    if kind == PacketType.FAST32:
        return FAST32
    if kind == PacketType.EXT:
        return EXT
    raise ValueError("unsupported fixed-size RT packet type")


def _header_bytes(header, size):
    if header.source not in (1, 2, 3) or header.destination not in (1, 2, 3, 255):
        raise ValueError("invalid node ID")
    if header.flags & ~2:
        raise ValueError("invalid RT flags")
    try:
        return HEADER.pack(
            b"VCLP", 1, 0, header.packet_type, header.flags, header.source,
            header.destination, header.stream, header.generation, header.boot,
            header.sequence, header.epoch, header.base_time_ns, size, header.count, 0,
        )
    except StructError as error:
        raise ValueError("header values out of range") from error


def _check_record(kind, record, types):
    slot, quality = record[:2]
    if quality & 0x80:
        raise ValueError("reserved quality bit")
    scalar = types.get(slot)
    if scalar not in SCALARS:
        raise ValueError("unknown slot or scalar type")
    if kind == PacketType.FAST32 and SCALARS[scalar] > 32:
        raise ValueError("scalar does not fit FAST32")
    if kind == PacketType.EXT and record[2] != scalar:
        raise ValueError("record does not match catalog type")
    if scalar == 11 and record[-1] not in (0, 1):
        raise ValueError("invalid boolean encoding")


def encode(header, records, types):
    layout = _layout(header.packet_type)
    if header.count != len(records) or not 0 < header.count * layout.size <= MAX_PAYLOAD:
        raise ValueError("invalid record count")
    payload = bytearray()
    for record in records:
        try:
            encoded = layout.pack(*record)
        except StructError as error:
            raise ValueError("record out of range") from error
        _check_record(header.packet_type, record, types)
        payload.extend(encoded)
    prefix = _header_bytes(header, len(payload))
    return prefix[:44] + crc32c(prefix + payload).to_bytes(4, "little") + payload


def decode(datagram, session, types):
    if not HEADER.size <= len(datagram) <= HEADER.size + MAX_PAYLOAD:
        raise ValueError("datagram length out of range")
    (magic, major, minor, kind, flags, source, destination, stream, generation,
     boot, sequence, epoch, base_time, size, count, checksum) = HEADER.unpack_from(datagram)
    if (magic, major, minor) != (b"VCLP", 1, 0):
        raise ValueError("unsupported protocol")
    layout = _layout(kind)
    if size != len(datagram) - HEADER.size or not count or count * layout.size != size:
        raise ValueError("payload length and record count disagree")
    if (source, stream, generation, boot, epoch) != (
        session.source, session.stream, session.generation, session.boot, session.epoch
    ) or destination not in (session.destination, 255):
        raise ValueError("packet does not match negotiated session")
    header = Header(kind, flags, source, destination, stream, generation, boot, sequence,
                    epoch, base_time, count)
    if crc32c(_header_bytes(header, size) + datagram[HEADER.size:]) != checksum:
        raise ValueError("CRC32C mismatch")
    records = tuple(layout.iter_unpack(datagram[HEADER.size:]))
    for record in records:
        _check_record(kind, record, types)
    return header, records


class Receiver:
    """Session is installed only after HELLO and initial snapshot by the caller."""

    def __init__(self):
        self._session = None
        self._last = None

    def install_snapshot(self, session, sequence):
        if type(sequence) is not int or not 0 <= sequence <= 0xffffffff:
            raise ValueError("invalid snapshot sequence")
        if session == self._session:
            raise ValueError("session already installed")
        self._session = session
        self._last = sequence

    def accept(self, datagram, types):
        if self._session is None:
            raise ValueError("HELLO and snapshot required")
        header, records = decode(datagram, self._session, types)
        delta = (header.sequence - self._last) & 0xffffffff
        if delta == 0 or delta >= 0x80000000:
            raise ValueError("duplicate or reordered packet")
        self._last = header.sequence
        return header, records, delta - 1
