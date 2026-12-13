"""Host raw CAN observation in the Capture clock domain."""
from dataclasses import dataclass


@dataclass(frozen=True)
class RawFrame:
    boot: str
    bus: int
    sequence: int
    epoch: int
    source_ns: int
    rx_ns: int
    quality: int
    payload: bytes
    fd: bool = True
    brs: bool = True
    identifier: int = 0x321
    dlc: int = 8
    extended: bool = False
    tx: bool = False
    request_id: int = 0
