"""Read-only SN01 support snapshot from existing Engineering command results."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import re
import sys
from uuid import UUID

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.diagnostics.events import CoreEvent, RECORD

COMMANDS = ('identify', 'system-status', 'diagnostics', 'deploy-status', 'dataset-list', 'record-status')
MAX_INPUT = 8 * 1024 * 1024
HEX = re.compile(r'[0-9a-f]{64}')
STATUS = frozenset(('READY', 'RUNNING', 'DEGRADED', 'FAULT', 'OFFLINE', 'UNAVAILABLE',
                    'IDLE', 'OPEN', 'COMPLETE', 'INCOMPLETE', 'COMMITTED', 'IN_DOUBT',
                    'LOCKED', 'ACQUIRING', 'HOLDOVER', 'PARTITIONED', 'INVALID', 'UP', 'DOWN'))


def load_json(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(MAX_INPUT + 1)
    if len(raw) > MAX_INPUT:
        raise ValueError('diagnostic input exceeds bound')
    return json.loads(raw)


def number(value, bits=64):
    return value if type(value) is int and 0 <= value < 2**bits else None


def digest(value):
    return value if isinstance(value, str) and HEX.fullmatch(value) else None


def identity(value):
    try:
        return str(UUID(value)) if isinstance(value, str) else None
    except ValueError:
        return None


def status(value):
    return value if isinstance(value, str) and value in STATUS else None


def obj(value):
    return value if isinstance(value, dict) else {}


def device_fields(value):
    data = obj(value)
    firmware = data.get('firmware')
    return {'identity': identity(data.get('identity')), 'boot': identity(data.get('boot')),
            'firmware': firmware if isinstance(firmware, str) and re.fullmatch(r'[A-Za-z0-9._:+/-]{1,128}', firmware) else None,
            'generation': number(data.get('generation'), 32), 'catalog_hash': digest(data.get('catalog_hash'))}


def time_fields(value):
    data = obj(value)
    if not data:
        return None
    from core.time.status import TimeStatus
    # Reuse the ICD-06 host validation, not a second synchronization policy.
    clock = TimeStatus(UUID(data['domain']), data['epoch'], UUID(data['master']), data['term'],
                       data['quality'], data['uncertainty_ns'], data['last_sync_ns'])
    return asdict(clock) | {'domain': str(clock.domain), 'master': str(clock.master)}


def samples(rows, profile):
    if rows is None:
        rows = []
    if not isinstance(rows, list) or len(rows) > 1024:
        raise ValueError('invalid diagnostic sample list')
    admitted = {channel['name']: channel for channel in profile['periodic']}
    seen = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('name'), str):
            raise ValueError('invalid diagnostic sample')
        name = row['name']
        if name not in admitted:  # no unreviewed extension or free-text copied
            continue
        channel = admitted[name]
        if name in seen or row.get('uuid') != channel['uuid'] or row.get('kind') != channel['type']['kind'] or row.get('unit') != channel['unit']:
            raise ValueError('duplicate or incompatible SystemCore sample')
        quality = number(row.get('quality'), 7)
        source = number(row.get('source_ns'))
        if quality is None or source is None:
            raise ValueError('invalid sample metadata')
        value = row.get('value')
        kind = row['kind']
        if not quality & 1:
            value = None  # invalid placeholder zero is not an observation
        elif kind == 'array':
            if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{32}', value):
                raise ValueError('invalid diagnostic UUID payload')
        elif kind == 'bool':
            if type(value) not in (int, bool) or value not in (0, 1):
                raise ValueError('invalid diagnostic bool')
        elif kind in ('u8', 'u32', 'u64'):
            if number(value, int(kind[1:])) is None:
                raise ValueError('invalid diagnostic counter')
        else:
            raise ValueError('unsupported SystemCore diagnostic type')
        seen[name] = {'value': value, 'quality': quality, 'source_ns': source,
                      'availability': 'UNAVAILABLE' if value is None else 'OBSERVED'}
    return {name: {'uuid': channel['uuid'], 'kind': channel['type']['kind'], 'unit': channel['unit'],
                   **seen.get(name, {'value': None, 'quality': None, 'source_ns': None, 'availability': 'UNAVAILABLE'})}
            for name, channel in admitted.items()}


def events(rows):
    if rows is None:
        return None
    if not isinstance(rows, list) or len(rows) > 4096:
        raise ValueError('invalid CoreEvent export')
    result = []
    for row in rows:
        raw = bytes.fromhex(row['record_v1'])
        if len(raw) != RECORD.size:
            raise ValueError('invalid CoreEvent length')
        version, quality, kind, flags, reserved, generation, epoch, first, seq, boot, domain, node, core, count, last, subject, artifact, arg0, arg1, producer = RECORD.unpack(raw)
        event = CoreEvent(quality, kind, flags, generation, epoch, first, seq, UUID(bytes=boot), domain,
                          node, core, count, last, UUID(bytes=subject), artifact, arg0, arg1, UUID(bytes=producer))
        if version != 1 or reserved or event.encode() != raw:
            raise ValueError('invalid CoreEvent encoding')
        result.append(asdict(event) | {'boot': str(event.boot), 'subject': str(event.subject),
                                      'producer': str(event.producer), 'artifact': event.artifact.hex()})
    return result


def inspect(exports, profile=None):
    if not isinstance(exports, dict):
        raise ValueError('expected exported command result mapping')
    if profile is None:
        from core.diagnostics.profiles import logging_plan
        profile = logging_plan([])['system_core']
    device = device_fields(exports.get('identify'))
    end = device_fields(exports.get('identify_after')) if 'identify_after' in exports else None
    sys_status = obj(exports.get('system-status'))
    health = obj(sys_status.get('health'))
    deploy = obj(exports.get('deploy-status'))
    dataset = obj(exports.get('dataset-list'))
    record = obj(exports.get('record-status'))
    # Deliberately omit credentials, endpoints, arbitrary messages, named datasets and raw requests.
    return {'schema_version': 1, 'scope': 'diagnostic_snapshot', 'qualification': 'NOT_EVALUATED',
            'coherence': 'UNKNOWN' if end is None or any(v is None for v in device.values()) else
                         'SAME_IDENTITY' if device == end else 'IDENTITY_CHANGED',
            'available_commands': [name for name in COMMANDS if exports.get(name) is not None],
            'device': device, 'device_after': end,
            'operating': status(sys_status.get('operating')),
            'health': {key: status(health.get(key)) for key in ('link', 'deployment', 'logging', 'power')},
            'time': time_fields(health.get('time')),
            'deployment': {'active': digest(deploy.get('active')), 'active_generation': number(deploy.get('active_generation'), 32),
                           'active_manifest_sha256': digest(deploy.get('active_manifest_sha256')), 'state': status(deploy.get('state'))},
            'dataset': {'working': digest(dataset.get('working'))},
            'recording': {'status': status(record.get('status')),
                          **{key: number(record.get(key)) for key in ('committed_segments', 'segments', 'bytes_committed',
                             'dropped_windows', 'dropped_observations', 'dropped_raw', 'dropped_core', 'failed_windows',
                             'values', 'lost', 'queue_pending_bytes', 'queue_capacity_bytes', 'block_high_water', 'block_pool_bytes')}},
            'system_core': samples(exports.get('diagnostics'), profile),
            'fault_events': events(exports.get('fault_events'))}


def collect(client):
    """Use an already admitted Engineering reader session, never send write commands."""
    results = {}
    for command in COMMANDS:
        try:
            results[command] = client.call(command)
        except (RuntimeError, OSError, ValueError):
            results[command] = None  # do not leak remote exception messages
    try:
        results['identify_after'] = client.call('identify')
    except (RuntimeError, OSError, ValueError):
        results['identify_after'] = None
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--export', type=Path, help='JSON mapping of existing command names to result objects')
    source.add_argument('--port', type=int, help='existing IPv4 loopback Engineering owner')
    parser.add_argument('--credentials', type=Path, help='existing private reader credential file, never exported')
    args = parser.parse_args()
    try:
        if args.export:
            result = inspect(load_json(args.export))
        else:
            from engineering.network.client import Client
            if args.credentials is None:
                parser.error('--credentials required for live reader')
            with Client(('127.0.0.1', args.port)) as client:
                client.hello(client.call('identify'), load_json(args.credentials)['reader'])
                result = inspect(collect(client))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError):
        print(json.dumps({'status': 'INVALID_OR_UNAVAILABLE', 'qualification': 'NOT_EVALUATED'}))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 2 if result['coherence'] == 'IDENTITY_CHANGED' else 0


if __name__ == '__main__':
    raise SystemExit(main())
