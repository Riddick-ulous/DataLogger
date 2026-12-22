from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import UUID
from core.catalog.catalog import Catalog
from core.admission.resources import RESOURCES, evaluate
from services.logging.plan import LoggingTable
from services.deployment.local import LocalDeployment
from services.deployment.manifest import DeploymentManifest
from core.diagnostics import profiles


def uid(number):
    return str(UUID(int=number))


def descriptor(number, kind='u64', capabilities=('loggable',)):
    return dict(object_id=uid(number), name=f'Signal.{number}', source_key=f'test:{number}',
                owner='test', kind='signal', capabilities=list(capabilities), unit='1',
                dimension='dimensionless', type={'kind': kind})


class ConfigurationNegativeTests(unittest.TestCase):
    def setUp(self):
        self.units = {'1': 'dimensionless'}
        self.catalog = Catalog([descriptor(1), descriptor(2, 'bool'), descriptor(3, capabilities=()),
                                dict(descriptor(4), type={'kind': 'bytes', 'max_length': 4})], self.units, 1)
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        # Isolate LoggingTable admission from the production diagnostics profile contents.
        fixture = self.root / 'profile.json'
        fixture.write_text(json.dumps({'SystemCore': {'periodic': [{'uuid': uid(99)}]}}))
        patcher = patch.object(profiles, 'PROFILE_FILE', fixture)
        patcher.start()
        self.addCleanup(patcher.stop)

    def compile(self, rows, **kwargs):
        return LoggingTable.compile(dict(schema=1, generation=1, selections=rows), self.catalog, **kwargs)

    def test_conflicting_catalog_identity_and_source(self):
        for rows in ([descriptor(1), dict(descriptor(2), object_id=uid(1))],
                     [descriptor(1), dict(descriptor(2), source_key='test:1')]):
            with self.assertRaises(ValueError):
                Catalog(rows, self.units, 1)
        original = self.catalog.sha256
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            self.catalog.merge([dict(descriptor(1), name='conflict')], 2)
        self.assertEqual(self.catalog.sha256, original)

    def test_invalid_types_rates_and_corrupt_catalog(self):
        for schema in ({'kind': 'unknown'}, {'kind': 'f64'}, {'kind': 'array', 'dimensions': [0], 'element': {'kind': 'u8'}}):
            with self.assertRaises(ValueError):
                Catalog([dict(descriptor(1), type=schema)], self.units, 1)
        for rate in (-1, True, float('nan'), float('inf')):
            with self.assertRaisesRegex(ValueError, 'rate'):
                Catalog([dict(descriptor(1), timing={'nominal_update_hz': rate})], self.units, 1)
        for data in (b'{', b'{"schema_version":2}', b'{"schema_version":1,"objects":null,"units":{}}'):
            with self.assertRaises(ValueError):
                Catalog.load(data, 1)

    def test_stale_catalog_handle(self):
        handle = self.catalog.handle(uid(1))
        newer = self.catalog.merge([], 2)
        with self.assertRaisesRegex(ValueError, 'stale'):
            newer.resolve(handle)
        self.assertEqual(newer.resolve(newer.handle(uid(1)))['object_id'], uid(1))

    def test_logging_selection_and_rate_rejections(self):
        row = dict(object_id=uid(1), mode='periodic', interval_ns=10_000_000)
        self.assertEqual(self.compile([row], rate_limit=100).reserved_user_rate, 100)
        invalid = [([dict(row, object_id=uid(100))], 'Unknown'), ([row, row], 'duplicate'),
                   ([dict(row, object_id=uid(99))], 'mandatory'), ([dict(row, object_id=uid(3))], 'recordable'),
                   ([dict(row, object_id=uid(4))], 'scalar'), ([dict(row, interval_ns=True)], 'Invalid'),
                   ([dict(row, mode='delta', delta=2, hysteresis=2)], 'delta'),
                   ([dict(row, condition=uid(1))], 'Boolean'), ([dict(row, condition=uid(100))], 'Unknown'),
                   ([dict(row, burst_interval_ns=10_000_000, burst_duration_ns=1)], 'burst')]
        for rows, reason in invalid:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                self.compile(rows)
        with self.assertRaisesRegex(ValueError, 'storage rate'):
            self.compile([row], rate_limit=99)
        with self.assertRaisesRegex(ValueError, 'channel admission'):
            self.compile([row], channel_limit=0)

    def test_corrupt_logging_profile(self):
        profiles.PROFILE_FILE.write_text('{')
        with self.assertRaises(ValueError):
            self.compile([])

    def test_resource_admission(self):
        config = dict(capacity=dict.fromkeys(RESOURCES, 10), mandatory_system=dict.fromkeys(RESOURCES, 4),
                      core_budget_ppm={'app': 500000})
        demand = dict(resources=dict.fromkeys(RESOURCES, 6), tasks=[])
        self.assertTrue(evaluate(config, demand)['admitted'])
        demand['resources']['ipc_bytes'] = 7
        demand['tasks'] = [dict(id='t', core='app', period_ns=10, execution_budget_ns=6)]
        result = evaluate(config, demand)
        self.assertFalse(result['admitted'])
        self.assertEqual(result['rejections'], ['CAPACITY_EXCEEDED:ipc_bytes', 'CPU_BUDGET_EXCEEDED:app'])
        self.assertEqual(result['physical_timing'], 'UNKNOWN')
        demand['tasks'][0]['core'] = 'unknown'
        with self.assertRaises(ValueError):
            evaluate(config, demand)

    @unittest.skipUnless(hasattr(os, 'O_DIRECTORY'), 'POSIX deployment sync required')
    def test_stale_deployment_generation_retains_previous_verified_state(self):
        def manifest(marker):
            ref = 'sha256:' + sha256(marker).hexdigest()
            return json.dumps(dict(deployment_id=ref, project_id=uid(1), variant_id=uid(2),
                catalog_hash=ref, hardware_profile='P1', components={'Linux': {'image': ref, 'apps': []}},
                dataset=ref, logging=ref, resources=ref, abi={'major': 1, 'minor': 2})).encode()
        runtime = SimpleNamespace(prepare=lambda m: m, activate_at_boundary=lambda _: None, verify=lambda _: True)
        service = LocalDeployment(self.root / 'state.json', authorize=lambda *_: True,
                                  admit=lambda _, raw: DeploymentManifest.parse(raw), runtime=runtime,
                                  read_generation=lambda: 1)
        first = service.activate('test', manifest(b'a'))
        with self.assertRaisesRegex(RuntimeError, 'generation readback'):
            service.activate('test', manifest(b'b'))
        state = service.status()
        self.assertEqual((state['active'], state['active_generation'], state['state']), (first, 1, 'IN_DOUBT'))
