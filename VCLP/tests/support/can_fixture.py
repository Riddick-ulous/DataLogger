"""Synthetic CAN ingress vectors for the existing CLI and native host FIFO.

Not a physical bus timing model. No real CAN transmission or MDF writing.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

# Direct script entry point, also usable as an imported test helper.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from core.can.frame import CanFrame, DLC_LENGTHS

# services/capture/host_raw_can.hpp and services/mdf/native/raw_can.cpp.
ROW = struct.Struct('<IQQII16sBBBBB64sI')


def frames(seed=42):
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError('seed must be uint32')
    modes = [(dlc, ext, 0) for dlc in range(9) for ext in (False, True)]
    modes += [(dlc, ext, 4 | extra) for dlc in range(16)
              for ext in (False, True) for extra in (0, 8, 16, 24)]
    for i, (dlc, ext, flags) in enumerate(modes):
        identifier = (0x1fffffff if ext else 0x7ff) if dlc % 2 else 0
        data = hashlib.sha512(f'{seed}:{i}'.encode('ascii')).digest()[:DLC_LENGTHS[dlc]]
        frame = CanFrame(identifier, data, dlc, ext, bool(flags & 4), bool(flags & 8))
        flags |= int(ext) | (2 if i % 3 == 0 else 0)
        yield i, i % 4, frame, flags


def cli_jsonl(seed=42):
    # The CLI assigns its own timestamps and sequence; it cannot inject gaps.
    return ''.join(json.dumps(dict(command='can-frame', bus=bus, id=frame.identifier,
                                   dlc=frame.dlc, flags=flags, payload=frame.payload.hex()),
                              sort_keys=True, separators=(',', ':')) + '\n'
                   for _, bus, frame, flags in frames(seed)).encode('ascii')


def raw_fifo(seed=42):
    boot = hashlib.sha256(f'fixture:{seed}'.encode('ascii')).digest()[:16]
    result = bytearray()
    for i, bus, frame, flags in frames(seed):
        source = 1_000_000 + (i // 4) * 100_000
        receive = source + 500
        gap = 3 if i == 20 else 0
        sequence = i + 1 + (3 if i >= 20 else 0)
        result.extend(ROW.pack(frame.identifier, source, receive, sequence, 0, boot,
                               bus, len(frame.payload), frame.dlc, flags, 1,
                               frame.payload, gap))
    return bytes(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--format', choices=('cli-jsonl', 'raw-fifo'), required=True)
    parser.add_argument('--seed', type=int, default=42)
    args = parser.parse_args()
    try:
        data = (cli_jsonl if args.format == 'cli-jsonl' else raw_fifo)(args.seed)
    except ValueError as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write(data)


if __name__ == '__main__':
    main()
