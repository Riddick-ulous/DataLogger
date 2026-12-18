import json
import unittest
from uuid import UUID
from ci.device_support import collect, inspect
from core.diagnostics.events import CoreEvent


def uid(n):
    return str(UUID(int=n))


PROFILE = {'periodic': [{'name': name, 'uuid': uid(i), 'type': {'kind': 'u64'}, 'unit': 'count'}
                       for i, name in enumerate(('System.Can.0.Rx', 'System.Can.0.Drops', 'System.Core.0.DeadlineMiss'), 1)]}


def sample(i, value, quality):
    channel = PROFILE['periodic'][i]
    return dict(name=channel['name'], uuid=channel['uuid'], kind='u64', unit='count', value=value,
                source_ns=2**63 + 1, quality=quality)


class DeviceSupportTests(unittest.TestCase):
    def test_zero_invalid_and_absent_are_distinct(self):
        result = inspect({'diagnostics': [sample(0, 0, 1), sample(1, 0, 0)]}, PROFILE)
        a, b, c = result['system_core'].values()
        self.assertEqual((a['value'], a['quality'], a['source_ns']), (0, 1, 2**63+1))
        self.assertIsNone(b['value'])
        self.assertEqual(b['quality'], 0)
        self.assertIsNone(c['quality'])
        self.assertIsNone(result['fault_events'])

    def test_identity_time_and_redaction(self):
        device = dict(identity=uid(1), boot=uid(2), firmware='v1', generation=3, catalog_hash='a'*64,
                      key='DO_NOT_EXPORT', endpoint=['127.0.0.1', 1234])
        exports = {'identify': device, 'identify_after': device, 'credentials': 'DO_NOT_EXPORT',
                   'deploy-status': {'active': 'b'*64, 'active_generation': 0, 'state': 'COMMITTED'},
                   'dataset-list': {'working': 'c'*64, 'named': ['DO_NOT_EXPORT']},
                   'record-status': {'status': 'OPEN', 'lost': 0, 'error': 'DO_NOT_EXPORT'},
                   'system-status': {'health': {'time': dict(domain=uid(3), master=uid(4), epoch=2,
                       term=3, quality='LOCKED', uncertainty_ns=5, last_sync_ns=2**63)}}}
        result = inspect(exports, PROFILE)
        self.assertEqual(result['coherence'], 'SAME_IDENTITY')
        self.assertEqual(result['deployment']['active_generation'], 0)
        self.assertEqual(result['recording']['lost'], 0)
        self.assertEqual(result['time']['last_sync_ns'], 2**63)
        self.assertNotIn('DO_NOT_EXPORT', json.dumps(result))
        exports['identify_after'] = dict(device, boot=uid(9))
        self.assertEqual(inspect(exports, PROFILE)['coherence'], 'IDENTITY_CHANGED')

    def test_bad_samples(self):
        for rows in ([sample(0, -1, 1)], [sample(0, 0, True)], [sample(0, 0, 1)]*2,
                     [dict(sample(0, 0, 1), uuid=uid(9))]):
            with self.assertRaises(ValueError):
                inspect({'diagnostics': rows}, PROFILE)

    def test_core_event_reuse(self):
        event = CoreEvent(1, 2, 1, 3, 4, 5, 6, UUID(int=1), 1, 0, 0, 1, 5,
                          UUID(int=2), bytes(32), 0, 1, UUID(int=3))
        raw = event.encode()
        result = inspect({'fault_events': [{'record_v1': raw.hex()}]}, PROFILE)
        self.assertEqual(result['fault_events'][0]['epoch'], 4)
        with self.assertRaises(ValueError):
            inspect({'fault_events': [{'record_v1': raw[:-1].hex()}]}, PROFILE)

    def test_read_only_collection(self):
        calls = []
        class FixtureClient:
            def call(self, name):
                calls.append(name)
                if name == 'deploy-status':
                    raise RuntimeError('private')
                return {}
        result = collect(FixtureClient())
        self.assertEqual(calls, ['identify', 'system-status', 'diagnostics', 'deploy-status',
                                 'dataset-list', 'record-status', 'identify'])
        self.assertIsNone(result['deploy-status'])
        self.assertNotIn('private', json.dumps(result))
