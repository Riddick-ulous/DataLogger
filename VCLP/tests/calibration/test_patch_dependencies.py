"""Optimistic patch admission checks the authoritative local dependency set."""
import unittest
from uuid import UUID

from core.catalog.catalog import Catalog
from core.datasets.revision import Dataset
from engineering.common.session import EngineeringSession
from services.calibration.patch import revision_sets


class DependencyRevisionTest(unittest.TestCase):
    def test_dependency_changes_conflict_with_otherwise_disjoint_write(self):
        first, derived = (str(UUID(int=index)) for index in (1, 2))
        descriptors = [
            {'object_id': identity, 'name': f'Cal.{index}', 'source_key': f'cal:{index}',
             'kind': 'parameter', 'capabilities': ['calibratable'], 'owner': 'test', 'unit': '1', 'dimension': 'dimensionless',
             'type': {'kind': 'u32'}, 'dependencies': dependencies}
            for index, (identity, dependencies) in enumerate(((first, []), (derived, [first])))
        ]
        catalog = Catalog(descriptors, {'1': 'dimensionless'}, 1)
        old = Dataset.create(catalog, {first: 7, derived: 8})
        current = Dataset.create(catalog, {first: 9, derived: 8})
        writes, dependencies = revision_sets(catalog, old, [derived])
        self.assertEqual(set(dependencies), {first})

        class Calibration:
            def __init__(self):
                self.catalog = catalog
                self.active = current
                self.history = {old.identity: old}
                self.transactions = {}

        calibration = Calibration()
        eng = EngineeringSession('operator', calibration=calibration, authorize=lambda *_: True)
        patch = [dict(object=derived, plane='scalar', coordinates=[], operation='set', value=10)]
        with self.assertRaisesRegex(ValueError, 'match the authoritative'):
            eng.stage_patch(UUID(int=20), old.identity, patch, 1, expected={
                'objects': writes, 'dependencies': {},
            })
        with self.assertRaisesRegex(ValueError, 'Calibration conflict: ' + first):
            eng.stage_patch(UUID(int=21), old.identity, patch, 1, expected={
                'objects': writes, 'dependencies': dependencies,
            })
        self.assertEqual(calibration.transactions, {})
