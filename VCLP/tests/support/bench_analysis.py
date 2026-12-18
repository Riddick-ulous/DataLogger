"""Offline SN01 bench analysis. JSONL adapter, not hardware or acceptance authority.

Frame keys follow existing raw CAN fields. Stream identifies the actual sequence
counter scope, not necessarily a CAN bus. Timing rows must carry compatible-clock
admission explicitly; source time must not be substituted for RX-end time.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import file_digest
import json
from pathlib import Path
import sys

from can_fixture import ROW
from core.can.frame import CanFrame

LIMIT_NS = 500_000  # ICD-05 / G2: RX end to available User Store


def uint(value, bits, name):
    if type(value) is not int or not 0 <= value < 2**bits:
        raise ValueError(f'invalid {name}')
    return value


def frame_key(row):
    bus = uint(row['bus'], 2, 'bus')
    flags = uint(row['flags'], 5, 'flags')
    if flags & 16 and not flags & 4:
        raise ValueError('ESI on classic CAN')
    frame = CanFrame(row['id'], bytes.fromhex(row['payload']), row['dlc'],
                     bool(flags & 1), bool(flags & 4), bool(flags & 8))
    return bus, frame.identifier, frame.dlc, flags, frame.payload


class Stats:
    def __init__(self):
        self.count = self.total = self.over_limit = 0
        self.minimum = self.maximum = self.max_abs = None

    def add(self, value, limit=None):
        self.count += 1
        self.total += value
        self.minimum = value if self.minimum is None else min(self.minimum, value)
        self.maximum = value if self.maximum is None else max(self.maximum, value)
        self.max_abs = abs(value) if self.max_abs is None else max(self.max_abs, abs(value))
        self.over_limit += int(limit is not None and value > limit)

    def report(self):
        return dict(count=self.count, min_ns=self.minimum, max_ns=self.maximum,
                    mean_ns=self.total / self.count if self.count else None,
                    max_abs_ns=self.max_abs, over_limit=self.over_limit)


def compare(expected, observed, *, synthetic=False):
    wanted, seen = Counter(), Counter()
    streams, previous = defaultdict(Counter), {}
    delay = Stats()
    unknown_delay = invalid_delay = 0
    for row in expected:
        wanted[frame_key(row)] += 1
    for row in observed:
        seen[frame_key(row)] += 1
        stream = row.get('stream', 'global' if synthetic else None)
        if not isinstance(stream, str) or not stream:
            raise ValueError('explicit sequence stream required for observed hardware data')
        boot = row['boot']
        if not isinstance(boot, str) or len(bytes.fromhex(boot)) != 16:
            raise ValueError('invalid boot identity')
        epoch = uint(row['epoch'], 32, 'epoch')
        sequence = uint(row['sequence'], 32, 'sequence')
        source = row.get('source_ns')
        receive = uint(row['receive_ns'], 64, 'receive_ns')
        if source is not None:
            uint(source, 64, 'source_ns')
        stats = streams[stream]
        stats['frames'] += 1
        stats['reported_lost_before'] += uint(row.get('lost_before', 0), 32, 'lost_before')
        old = previous.get(stream)
        if old is not None:
            oboot, oepoch, oseq, oreceive, osource = old
            if boot != oboot:
                stats['boot_changes'] += 1
            elif epoch != oepoch:
                stats['epoch_changes'] += 1
            else:
                delta = (sequence - oseq) & 0xffffffff
                if not delta:
                    stats['duplicate_sequence'] += 1
                elif delta >= 2**31:
                    stats['sequence_backward_or_ambiguous'] += 1
                else:
                    stats['sequence_gaps'] += delta - 1
                    stats['sequence_wraps'] += int(sequence < oseq)
                stats['receive_time_backward'] += int(receive < oreceive)
                if source is not None and osource is not None:
                    stats['source_time_backward'] += int(source < osource)
        previous[stream] = boot, epoch, sequence, receive, source
        if source is None or row.get('clock_compatible', synthetic) is not True:
            unknown_delay += 1
        elif receive < source:
            invalid_delay += 1
        else:
            delay.add(receive - source)
    buses = {}
    missing, unexpected = wanted - seen, seen - wanted
    for bus in range(4):
        def count(values):
            return sum(n for key, n in values.items() if key[0] == bus)
        buses[str(bus)] = dict(expected=count(wanted), observed=count(seen),
                               unmatched_expected=count(missing), unmatched_observed=count(unexpected))
    return dict(expected_frames=sum(wanted.values()), observed_frames=sum(seen.values()),
                per_bus=buses, exact_multiset_match=bool(wanted) and wanted == seen,
                sequence_streams={name: dict(value) for name, value in streams.items()},
                source_to_receive=delay.report(), unknown_source_delay=unknown_delay,
                invalid_source_delay=invalid_delay)


def timing(rows):
    clocks, releases = {}, {}
    counters = Counter()
    periods, jitter = defaultdict(Stats), defaultdict(Stats)
    local, remote = Stats(), Stats()
    for row in rows:
        kind = row['kind']
        if kind == 'counter':
            stream, boot, epoch = row['stream'], row['boot'], uint(row['epoch'], 32, 'epoch')
            bits = row['counter_bits']
            if type(bits) is not int or not 2 <= bits <= 64:
                raise ValueError('invalid counter width')
            value = uint(row['counter_ticks'], bits, 'counter_ticks')
            old = clocks.get(stream)
            if old:
                oboot, oepoch, obits, previous = old
                if boot != oboot:
                    counters['counter_boot_changes'] += 1
                elif epoch != oepoch or bits != obits:
                    counters['counter_mapping_changes'] += 1
                else:
                    delta = (value - previous) % 2**bits
                    if delta >= 2**(bits - 1):
                        counters['counter_backward_or_ambiguous'] += 1
                    elif value < previous:
                        counters['counter_wrap_candidates'] += 1
            clocks[stream] = boot, epoch, bits, value
            counters['counter_samples'] += 1
        elif kind == 'scheduler':
            task = row['task']
            stamp = uint(row['release_ns'], 64, 'release_ns')
            period = uint(row['period_ns'], 64, 'period_ns')
            if period == 0:
                raise ValueError('zero scheduler period')
            identity = (row['boot'], row['epoch'], row['domain'], period)
            old = releases.get(task)
            if old and old[0] == identity:
                if stamp < old[1]:
                    counters['scheduler_backward'] += 1
                else:
                    elapsed = stamp - old[1]
                    periods[task].add(elapsed)
                    jitter[task].add(elapsed - period)
            elif old:
                counters['scheduler_context_changes'] += 1
            releases[task] = identity, stamp
            counters['scheduler_samples'] += 1
        elif kind == 'user_store':
            end = row.get('rx_end_ns')
            for name, stats in (('local', local), ('remote', remote)):
                available = row.get(name + '_available_ns')
                if end is None or available is None or row.get(name + '_clock_compatible') is not True:
                    counters[name + '_unknown'] += 1
                    continue
                delta = uint(available, 64, 'available_ns') - uint(end, 64, 'rx_end_ns')
                if delta < 0:
                    counters[name + '_invalid'] += 1
                else:
                    stats.add(delta, LIMIT_NS)
        else:
            raise ValueError(f'unknown timing kind: {kind}')
    return dict(events=dict(counters), scheduler={name: dict(period=periods[name].report(),
                period_error=jitter[name].report()) for name in sorted(releases)},
                rx_end_to_local=local.report(), rx_end_to_remote=remote.report(),
                reference_limit_ns=LIMIT_NS, wcet='NOT_EVALUATED')


def read_jsonl(path):
    with path.open(encoding='utf-8') as stream:
        for number, line in enumerate(stream, 1):
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError('expected object')
                yield row
            except ValueError as exc:
                raise ValueError(f'{path}:{number}: {exc}') from exc


def read_fifo(path):
    with path.open('rb') as stream:
        while data := stream.read(ROW.size):
            if len(data) != ROW.size:
                raise ValueError('truncated raw FIFO record')
            ident, source, receive, seq, epoch, boot, bus, length, dlc, flags, quality, data, lost = ROW.unpack(data)
            if length > 64:
                raise ValueError('invalid raw payload length')
            yield dict(id=ident, source_ns=source, receive_ns=receive, sequence=seq, epoch=epoch,
                       boot=boot.hex(), bus=bus, dlc=dlc, flags=flags, quality=quality,
                       payload=data[:length].hex(), lost_before=lost)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected', required=True, type=Path)
    parser.add_argument('--observed', required=True, type=Path)
    parser.add_argument('--timing', type=Path)
    parser.add_argument('--observed-format', choices=('jsonl', 'raw-fifo'), default='jsonl')
    parser.add_argument('--input-kind', choices=('synthetic', 'external'), required=True)
    args = parser.parse_args()
    try:
        if args.input_kind == 'external' and args.observed_format == 'raw-fifo':
            raise ValueError('external data requires JSONL with explicit stream and clock provenance')
        reader = read_fifo if args.observed_format == 'raw-fifo' else read_jsonl
        result = dict(schema_version=1, input_kind=args.input_kind, physical_qualification='NOT_RUN',
                      g2='NOT_EVALUATED', g4='NOT_EVALUATED',
                      frames=compare(read_jsonl(args.expected), reader(args.observed),
                                     synthetic=args.input_kind == 'synthetic'),
                      timing=timing(read_jsonl(args.timing)) if args.timing else None)
        result['input_sha256'] = {}
        for name in ('expected', 'observed', 'timing'):
            path = getattr(args, name)
            if path is not None:
                with path.open('rb') as stream:
                    result['input_sha256'][name] = file_digest(stream, 'sha256').hexdigest()
        print(json.dumps(result, indent=2, sort_keys=True))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f'invalid bench input: {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
