"""Profile validation adapted from ClusterManager workspace model tests."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID

from engineering.ui.workspace import DisplayConfig, Workspace, load_workspace, save_workspace


class WorkspaceTest(unittest.TestCase):
    def test_roundtrip_retains_geometry_and_independent_uuid_bindings(self):
        identity = str(UUID(int=5))
        a = DisplayConfig.create('Graph', 'Reference plot', [identity])
        b = DisplayConfig.create('Gauge', 'Comparison', [identity])
        profile = Workspace('Vehicle setup', 'SysAdmin', b'geometry', b'docks', (a, b))
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'Vehicle setup.json'
            save_workspace(path, profile)
            self.assertEqual(load_workspace(path), profile)
            data = json.loads(path.read_bytes())
            data['version'] = 3
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, 'explicit migration'):
                load_workspace(path)

    def test_duplicate_widget_identifiers_and_malformed_bindings_are_rejected(self):
        identity = str(UUID(int=5))
        with self.assertRaises(ValueError):
            DisplayConfig.create('Gauge', 'Test', ['Signal.Value1'])
        with self.assertRaisesRegex(ValueError, 'distinct'):
            DisplayConfig.create('Table', 'Table', [identity, identity])
        config = DisplayConfig.create('Graph', 'Test', [identity])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            Workspace('Comparison', 'SysAdmin', b'', b'', (config, config))
