"""Streaming, offline CAN stimulus profiles; timestamps are synthetic, never bus load."""
import argparse
from collections import Counter
from hashlib import sha256, sha512
import json
import sys

from can_fixture import ROW, frames
from core.can.frame import CanFrame, DLC_LENGTHS

DEFAULTS = {'basic': 4, 'four-bus': 584, 'burst-gap': 64, 'fd-boundary': 64, 'long': 100000}


def profile(name, seed=42, count=None):
    if name not in DEFAULTS or type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError('invalid profile or seed')
    count = DEFAULTS[name] if count is None else count
    if type(count) is not int or not 1 <= count <= 2**32 - 4:
        raise ValueError('invalid frame count')
    matrix = tuple(frames(seed))  # bounded 146-row mode table, not a capture buffer
    boot = sha256(f'profile:{name}:{seed}'.encode()).digest()[:16].hex()
    for i in range(count):
        bus = 0 if name == 'basic' else i % 4
        if name == 'four-bus':
            _, _, sample, flags = matrix[(i // 4) % len(matrix)]
            dlc, identifier = sample.dlc, sample.identifier
        elif name == 'fd-boundary':
            dlc, identifier, flags = (i // 4) % 16, 0x123 + bus, 12
        elif name == 'basic':
            dlc, identifier, flags = (0, 8, 9, 15)[i % 4], 0x123, (0, 0, 12, 12)[i % 4]
        else:
            dlc, identifier, flags = 8, 0x200 + bus, 12
        flags &= ~2  # synthetic receive stimulus, never recorded TX direction
        data = sha512(f'{name}:{seed}:{i}'.encode()).digest()[:DLC_LENGTHS[dlc]]
        frame = CanFrame(identifier, data, dlc, bool(flags & 1), bool(flags & 4), bool(flags & 8))
        source = 1_000_000 + (i // 16 if name == 'burst-gap' else i) * 100_000
        gap = 3 if name == 'burst-gap' and i == 16 else 0
        sequence = i + 1 + (3 if name == 'burst-gap' and i >= 16 else 0)
        yield dict(bus=bus, id=frame.identifier, dlc=frame.dlc, flags=flags,
                   payload=frame.payload.hex(), source_ns=source, receive_ns=source + 500,
                   sequence=sequence, epoch=0, boot=boot, quality=1, lost_before=gap)


def jsonline(row):
    return (json.dumps(row, sort_keys=True, separators=(',', ':')) + '\n').encode('ascii')


def encode(row, format):
    if format == 'expected-jsonl':
        return jsonline(row)
    if format == 'cli-jsonl':
        return jsonline(dict(command='can-frame', **{key: row[key] for key in ('bus', 'id', 'dlc', 'flags', 'payload')}))
    if format != 'raw-fifo':
        raise ValueError('unknown output format')
    payload = bytes.fromhex(row['payload'])
    return ROW.pack(row['id'], row['source_ns'], row['receive_ns'], row['sequence'], row['epoch'],
                    bytes.fromhex(row['boot']), row['bus'], len(payload), row['dlc'], row['flags'],
                    row['quality'], payload, row['lost_before'])


def summary(rows):
    counts = Counter()
    digest = sha256()
    gaps = 0
    for row in rows:
        counts[row['bus']] += 1
        gaps += row['lost_before']
        digest.update(jsonline(row))
    return dict(schema_version=1, input_kind='synthetic', physical_timing='NOT_RUN',
                expected_frames=sum(counts.values()), expected_per_bus=dict(counts),
                injected_sequence_gap=gaps, expected_jsonl_sha256=digest.hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('profile', choices=DEFAULTS)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--count', type=int)
    parser.add_argument('--format', choices=('expected-jsonl', 'cli-jsonl', 'raw-fifo', 'summary'), required=True)
    args = parser.parse_args()
    rows = profile(args.profile, args.seed, args.count)
    try:
        if args.format == 'summary':
            sys.stdout.buffer.write(jsonline(summary(rows)))
        else:
            for row in rows:
                sys.stdout.buffer.write(encode(row, args.format))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
