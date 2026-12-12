from pathlib import Path
import unittest

from engineering.sysadmin.can_routes import preview_route


class DbcReviewTest(unittest.TestCase):
    def test_rx_compiler_preserves_mux_and_scoped_source_identity(self):
        path = Path('tests/runtime/dbc/bus0.dbc')
        first = preview_route(path, 0, 'Intel', 'Value', 'RX')
        other = preview_route(path, 1, 'Intel', 'Value', 'RX')
        self.assertEqual((first['identifier'], first['field']['width'], first['field']['factor']), (801, 12, 0.25))
        self.assertEqual(first['field']['role'], 'm2')
        self.assertEqual(first['source_sha256'], other['source_sha256'])
        self.assertNotEqual(first['source_key'], other['source_key'])
        self.assertNotEqual(first['draft_sha256'], other['draft_sha256'])
        self.assertEqual(preview_route(path, 0, 'Intel', 'Value', 'RX'), first)

    def test_unavailable_direction_and_bad_configuration_are_explicit(self):
        path = Path('tests/runtime/dbc/bus0.dbc')
        with self.assertRaisesRegex(ValueError, 'TX design and admission'):
            preview_route(path, 0, 'Intel', 'Value', 'TX')
        with self.assertRaisesRegex(ValueError, 'route not found'):
            preview_route(path, 0, 'Intel', 'Missing', 'RX')
        with self.assertRaisesRegex(ValueError, 'bus'):
            preview_route(path, 4, 'Intel', 'Value', 'RX')
