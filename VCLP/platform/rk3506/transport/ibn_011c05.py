"""Read-only RT-A CAN acceptance: two classical and two FD vectors per bus."""
import argparse
import json
from pathlib import Path
import sys
import time

from ibn_011c04 import BenchPolicy, FIT, PINS, initial_can, require, sha
from services.deployment.bench_owner import open_ram_owner
from vclp_rk3506_link import Link

# Exact physical stimuli; no transmit operation is implemented here.
VECTORS = (
    (0x321, False, False, False, 8, bytes.fromhex('0123456789abcdef')),
    (0x18DAF110, True, False, False, 8, bytes.fromhex('fedcba9876543210')),
    (0x456, False, True, True, 15, bytes(range(64))),
    (0x18DAF111, True, True, True, 15, bytes(range(63, -1, -1))),
)


def matches(frame, bus, vector):
    ident, ide, fd, brs, dlc, payload = vector
    return (frame['bus'] == bus and frame['identifier'] == ident
            and frame['ide'] == ide and frame['fd'] == fd and frame['brs'] == brs
            and frame['dlc'] == dlc and frame['length'] == len(payload)
            and frame['payload'] == payload.hex() and frame['direction'] == 'RX'
            and not frame['rtr'])


def observe(link, baseline, bus, seconds, emit, *, clock=time.monotonic, sleep=time.sleep):
    boot = baseline['boot']
    cursor = baseline['diagnostics']['latest']
    initial = baseline['diagnostics']
    require(initial['live_mask'] == 3, 'Both passive controllers must be live')
    require(initial['invalid'] == 0 and initial['errors'] == [0, 0], 'Initial CAN errors present')
    seen = {}
    deadline = clock() + seconds
    emit({'event': 'READY', 'bus': bus, 'boot': boot, 'cursor': cursor,
          'vectors': [{'id': hex(v[0]), 'ide': v[1], 'fd': v[2], 'brs': v[3],
                       'dlc': v[4], 'payload': v[5].hex()} for v in VECTORS]})
    previous_ns = None
    while clock() < deadline:
        result = link.can_read(cursor, 8, boot, expected_fit=FIT)
        emit({'event': 'poll', 'data': result})
        diag = result['diagnostics']
        require(result['boot'] == boot, 'CAN boot changed')
        require(result['overwritten_before_filter'] == 0, 'Diagnostic ring overwrite')
        require(diag['live_mask'] == 3 and diag['invalid'] == initial['invalid']
                and diag['errors'] == initial['errors']
                and diag['sticky_irq'] == initial['sticky_irq'], 'CAN diagnostic error or controller loss')
        for frame in result['frames']:
            require(frame['bus'] == bus, 'Unexpected activity on other CAN controller')
            require(frame['timestamp_quality'] == 'LOCAL_FIFO_SERVICE_APPROX', 'Timestamp quality differs')
            now = frame['source_ns']
            require(previous_ns is None or now >= previous_ns, 'Local acquisition timestamp regressed')
            previous_ns = now
            for i, vector in enumerate(VECTORS):
                if matches(frame, bus, vector):
                    seen.setdefault(i, frame)
        cursor = result['cursor']
        if len(seen) == len(VECTORS):
            final = link.probe()
            require(final['boot'] == boot and final['status']['source'] == 1
                    and final['status']['fit_sha256'] == FIT and final['heartbeats_progressing'],
                    'Final target liveness or identity failed')
            return {'state': 'CAN_VECTORS_VERIFIED', 'bus': bus, 'boot': boot,
                    'matched': [seen[i] for i in range(len(VECTORS))], 'final': final,
                    'project_activation': False, 'timing_qualified': False}
        sleep(.1)
    return {'state': 'CAN_VECTORS_INCOMPLETE', 'bus': bus, 'boot': boot,
            'matched_indices': sorted(seen), 'missing_indices': sorted(set(range(len(VECTORS))) - seen.keys())}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('tools', 'registry', 'image', 'state-dir', 'evidence'):
        p.add_argument('--'+key, type=Path, required=True)
    p.add_argument('--bus', type=int, choices=(0, 1), required=True)
    p.add_argument('--seconds', type=int, default=90, choices=range(5, 301), metavar='5..300')
    a = p.parse_args()
    require((a.state_dir/'owner.json').is_file(), 'Existing trial journal required')
    for name, pin in PINS.items():
        require(sha((a.tools/name).read_bytes()) == pin, 'Pinned helper differs: '+name)
    link = Link('RT-A', a.registry, a.tools)
    policy = BenchPolicy(link.base, a.image)
    require((a.state_dir/'manifest.json').read_bytes() == policy.raw, 'Archived manifest differs')
    with open_ram_owner(a.registry, a.state_dir/'owner.json', link, policy.sizes,
                        authorize=policy.authorize, admit=policy.admit) as owner:
        baseline = initial_can(link, owner)['can']
        with a.evidence.open('x', encoding='utf-8') as out:
            def emit(row):
                line = json.dumps(row, sort_keys=True)
                print(line, file=out, flush=True)
                if row.get('event') != 'poll':
                    print(line, flush=True)
            emit({'event': 'baseline', 'data': baseline})
            try:
                result = observe(link, baseline, a.bus, a.seconds, emit)
            except (OSError, RuntimeError, ValueError, KeyError) as error:
                emit({'event': 'result', 'state': 'STOP', 'reason': str(error)})
                return 1
            emit({'event': 'result', **result})
            return 0 if result['state'] == 'CAN_VECTORS_VERIFIED' else 2


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        sys.exit('STOP: '+str(error))
