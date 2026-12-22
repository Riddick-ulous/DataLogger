"""Offscreen CAN Workspace edit and trusted split native execution."""
import importlib.util
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase, skipUnless

from engineering.sysadmin.project_process import verify_local_project
from simulation.transports.virtual_can import BusProfile
from simulation.virtual_ecu.authored_can import AuthoredCan
from simulation.virtual_ecu.authored_nodes import open_authored_node


@skipUnless(importlib.util.find_spec('PySide6'), 'pinned Qt environment required')
class AuthoredTxWorkspace(TestCase):
    def test_edit_save_reopen_build_and_send(self):
        from PySide6.QtWidgets import QApplication
        from engineering.ui.qt_desktop import SysAdmin

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)

        def until(predicate):
            deadline = monotonic() + 15
            while monotonic() < deadline:
                app.processEvents()
                if predicate():
                    return
                sleep(.01)
            self.fail('CAN Workspace operation did not complete')

        with TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / 'fixture'
            copytree('examples/sn01_distributed', fixture)
            path = fixture / 'project.json'
            config = json.loads(path.read_bytes())
            config['restbus'] = [
                {'name': 'Sensor', 'bus': 0, 'dbc': 'body.dbc', 'message': 'Body', 'fd': False, 'brs': False,
                 'values': {'Demand': 2.}, 'start_ns': 19_000_000, 'deadline_ns': 1_000_000,
                 'interval_ns': 20_000_000, 'jitter_ns': 0, 'min_event_ns': 0},
            ]
            path.write_text(json.dumps(config))
            source = fixture / 'producer.c'
            source.write_text(source.read_text().replace('#include "project_tokens.h"',
                '#include "project_tokens.h"\n#include "project_tx.h"').replace(
                '    return publish(ctx, PROJECT_INPUT, PROJECT_OUTPUT, 1.0);', '''
    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    const uint64_t now = api->now_ns(ctx);
    vclp_status_t tx = project_send_BRAKES(ctx, now, now + 1000000, 7, 0, 231);
    if (tx != VCLP_OK) return tx;
    return publish(ctx, PROJECT_INPUT, PROJECT_OUTPUT, 1.0);'''))
            window = SysAdmin(layout=root / 'sysadmin.ini')
            try:
                window.load_project(path)
                until(lambda: window.project_path == path)
                window.validate_restbus()
                until(lambda: 'restbus:Sensor' in window.dbc_result.toPlainText())
                window.dbc_path.setText(str(fixture / 'body.dbc'))
                window.dbc_direction.setCurrentText('TX')
                window.dbc_message.setText('Brakes')
                window.tx_name.setText('BRAKES')
                window.tx_task.setValue(9)
                window.edit_tx_route()
                until(lambda: window.tx_routes.count() == 1)
                window.save_project()
                until(lambda: window.statusBar().currentMessage() == 'Project saved')
                self.assertEqual(json.loads(path.read_text())['tx'][0]['name'], 'BRAKES')
                window.remove_tx_route()
                self.assertEqual(window.tx_routes.count(), 0)
                window.load_project(path)
                until(lambda: window.tx_routes.count() == 1)
                window.select_tx_route(0)
                self.assertEqual((window.dbc_message.text(), window.tx_task.value()), ('Brakes', 9))
                window.build_project(distributed=True)
                until(lambda: window.project_result is not None or window.project_report.toPlainText() != '')
                self.assertIsNotNone(window.project_result, window.project_report.toPlainText())
                bundle = window.project_result['manifest']
            finally:
                window.close()
                app.processEvents()
            _, project, _ = verify_local_project(bundle)
            with open_authored_node(bundle, 1, '1a' * 16, 20_000_000) as node:
                can = AuthoredCan(42, [BusProfile(1_000_000, 4_000_000, 4)] * 4,
                                  project.descriptor['tx_routes'])
                can.advance(20_000_000, {1: node})
                can.sync({1: node})
                node.receive(0, 801, bytes.fromhex('0004000000000000'), 0, 20_000_000)
                self.assertTrue(node.advance(20_000_000))
                self.assertEqual([entry.state for entry in can.transfer(node)], ['QUEUED'])
                sent, = can.advance(21_000_000, {1: node})
                self.assertEqual((sent.request.owner, sent.request.frame.identifier,
                                  sent.request.frame.payload, sent.request.application_request_id),
                                 ('9', 802, b'\xe7\x00', 7))
