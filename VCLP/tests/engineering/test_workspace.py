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

    def test_mcu_sim_migration_orders_widgets_and_requires_explicit_uuid_mapping(self):
        from engineering.ui.legacy_layout import migrate_live_layout

        text = '''[layout]
schema_version = 1
name = "Trackside"
refresh_hz = 20
[[pages]]
id = "main"
[[widgets]]
id = "trace"
widget_type = "graph"
channel_id = "can0.example.Speed.Value"
x = 3
y = 1
unit = "km/h"
[[widgets]]
id = "value"
widget_type = "numeric"
channel_id = "can0.example.Speed.Value"
x = 1
y = 0
'''
        mapping = {'can0.example.Speed.Value': str(UUID(int=5))}
        name, displays = migrate_live_layout(text, mapping)
        self.assertEqual(name, 'Trackside')
        self.assertEqual([(display.config.kind, display.config.interval_ms) for display in displays],
                         [('Numeric', 50), ('Graph', 50)])
        self.assertEqual(displays[1].config.bindings, (mapping['can0.example.Speed.Value'],))
        self.assertEqual(migrate_live_layout(text, mapping)[1], displays)
        with self.assertRaisesRegex(ValueError, 'No explicit Catalog UUID'):
            migrate_live_layout(text, {})
        with self.assertRaisesRegex(ValueError, 'unsupported type'):
            migrate_live_layout(text.replace('"numeric"', '"control"'), mapping)
