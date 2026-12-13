import json
from pathlib import Path
import unittest

from core.can.dbc_tx import compile_tx
from core.catalog.catalog import Catalog, dbc_source_key
from core.config_compiler.runtime_bindings import compile_task_bindings


class ReferenceInterfaces(unittest.TestCase):
    def test_reference_owners_and_can_bindings_compile(self):
        path = Path('projects/reference_vehicle')
        draft = json.loads((path / 'interfaces.json').read_text())
        descriptors = []
        for signal in draft['signals']:
            bus, identifier = signal['bus'], signal['identifier']
            encoder = compile_tx((path / f'bus{bus}.dbc').read_text(), signal['message'])
            self.assertEqual(encoder.identifier, identifier)
            self.assertEqual(encoder.encode({signal['signal']: 0}).payload, bytes(8))
            descriptors.append({
                'object_id': signal['object_id'], 'name': signal['name'], 'owner': signal['owner'],
                'kind': 'signal', 'type': {'kind': 'f64', 'allow_nan': False, 'allow_inf': False},
                'source_key': dbc_source_key(str(bus), False, identifier, signal['message'], signal['signal']),
                'dimension': signal['dimension'], 'unit': signal['unit'], 'capabilities': ['measurable', 'loggable'],
            })
        catalog = Catalog(descriptors, draft['units'], 1)
        self.assertEqual([app['user_core'] for app in draft['apps']], list(range(4)))
        for tag, app in enumerate(draft['apps'], 1):
            artifact = json.loads(compile_task_bindings(catalog, 1, tag, app['owner'],
                                                       inputs=app['inputs'], outputs=app['outputs']))
            self.assertLess(app['declared_execution_budget_ns'], app['deadline_ns'])
            self.assertEqual(len(artifact['bindings']), 2)
            self.assertEqual(sum(row['writable'] for row in artifact['bindings']), 1)
