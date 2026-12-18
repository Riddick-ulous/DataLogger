from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from dashboard_fixtures import binding_cases, catalog, identity, workspace
from engineering.ui.workspace import DisplayConfig, Workspace, load_workspace, save_workspace


class DashboardFixtureTests(unittest.TestCase):
    def test_valid_bindings_and_deterministic_persistence(self):
        profile = workspace()
        registry = catalog()
        for display in profile.displays:
            for binding in display.bindings:
                self.assertIn('measurable', registry.resolve(registry.handle(binding))['capabilities'])
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'layout.json'
            save_workspace(path, profile)
            before = path.read_bytes()
            self.assertEqual(load_workspace(path), profile)
            save_workspace(path, workspace())
            self.assertEqual(path.read_bytes(), before)

    def test_invalid_uuid_and_binding_cardinality(self):
        display = workspace().displays[0]
        for bindings in (('invalid',), (identity(0),), (), (identity(1), identity(2))):
            with self.subTest(bindings=bindings), self.assertRaises(ValueError):
                replace(display, bindings=bindings)
        with self.assertRaises(ValueError):
            DisplayConfig(identity(200), 'Table', 'Duplicate', (identity(1), identity(1)))

    def test_unavailable_and_incompatible_candidates(self):
        registry = catalog()
        cases = binding_cases()
        with self.assertRaises(KeyError):
            registry.handle(cases['unavailable'].bindings[0])
        self.assertEqual(registry.resolve(registry.handle(cases['bytes'].bindings[0]))['type']['kind'], 'bytes')
        self.assertNotIn('measurable', registry.resolve(registry.handle(cases['not_measurable'].bindings[0]))['capabilities'])
        # Actual widget admission remains a Qt integration test.

    def test_sysinspect_ui_only_and_duplicate_display(self):
        self.assertEqual(Workspace('Inspect', 'SysInspect', b'', b'').displays, ())
        with self.assertRaises(ValueError):
            replace(workspace(), application='SysInspect')
        with self.assertRaises(ValueError):
            replace(workspace(), displays=(workspace().displays[0],) * 2)

    def test_corrupt_persisted_layout(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'layout.json'
            save_workspace(path, workspace())
            data = json.loads(path.read_bytes())
            for changes in ({'version': 2}, {'docks': '!!'}, {'displays': None}):
                path.write_text(json.dumps(data | changes))
                with self.assertRaises(ValueError):
                    load_workspace(path)
            path.write_text('{')
            with self.assertRaises(ValueError):
                load_workspace(path)
