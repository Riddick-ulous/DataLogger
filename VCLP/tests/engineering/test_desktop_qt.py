"""Connected offscreen Qt workflow using the real Virtual ECU and MDF output."""
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch

BUILD = Path("build/host")
QT = importlib.util.find_spec("PySide6") is not None


@unittest.skipUnless(QT and (BUILD / "vclp_virtual_runtime").is_file(), "Qt and native host build required")
class DesktopQtTest(unittest.TestCase):
    def wait(self, app, predicate):
        until = monotonic() + 8
        while monotonic() < until:
            app.processEvents()
            if predicate():
                return
            sleep(.01)
        self.fail("desktop operation did not complete")

    def snapshot(self, window, name):
        if folder := os.environ.get("VCLP_DESKTOP_SCREENSHOTS"):
            path = Path(folder)
            path.mkdir(parents=True, exist_ok=True)
            self.assertTrue(window.grab().save(str(path / f"{name}.png")))

    def test_close_drains_both_workers_without_delivering_window_callbacks(self):
        from threading import Event, get_ident

        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from engineering.ui.qt_shell import Shell

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        normal_started, transfer_started, release = Event(), Event(), Event()
        worker_results, ui_results = [], []
        gui_thread = get_ident()

        def run(started):
            started.set()
            if not release.wait(5):
                raise TimeoutError("test worker was not released")
            worker_results.append(get_ident())

        with TemporaryDirectory() as directory:
            shell = Shell("Shutdown test", layout=Path(directory) / "shell.ini")
            transfer = shell.worker_pool()
            try:
                shell.submit(lambda: run(normal_started), ui_results.append, ui_results.append)
                shell.submit(lambda: run(transfer_started), ui_results.append, ui_results.append, pool=transfer)
                self.assertTrue(normal_started.wait(2))
                self.assertTrue(transfer_started.wait(2))
                shell.close()
                self.assertTrue(shell.closing)
                self.assertFalse(shell.closed)
                shell.submit(lambda: self.fail("closed window accepted work"))
            finally:
                release.set()
                shell.close()
                self.wait(app, lambda: shell.closed)
            self.assertEqual(len(worker_results), 2)
            self.assertNotIn(gui_thread, worker_results)
            self.assertEqual(ui_results, [])
            self.assertFalse(shell.pending)
            self.assertFalse(shell._completions.isActive())

    def test_connected_workspaces_and_offline_mdf(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtCore import QItemSelectionModel, Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication, QDialog, QMessageBox
        from asammdf import MDF
        from mdfreader import Mdf
        from engineering.sysinspect.offline import channels, display_series
        from engineering.sysinspect.session_recording import SessionRecording
        from engineering.ui.desktop_services import identity
        from engineering.ui.qt_desktop import FindSys, SysAdmin
        from engineering.ui.qt_inspect import LiveChannelPicker, SysInspect
        from engineering.ui.time_window import format_number
        from engineering.ui.workspace import DisplayConfig, save_workspace
        from test_network import NetworkEngineering

        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            credentials = {"operator": "desktop-operator-test-00000", "reader": "desktop-reader-test-000000"}
            key_file = root / "keys.json"
            key_file.write_text(json.dumps(credentials))
            profile, raw_manifests, fixed = NetworkEngineering().deployment_profile(root)
            host = subprocess.Popen([sys.executable, "-m", "engineering.network.host",
                                     "--root", str(root), "--credentials", str(key_file),
                                     "--deployment-profile", str(profile)],
                                    stdout=subprocess.PIPE, text=True)
            windows = []
            try:
                self.assertTrue(select.select([host.stdout], [], [], 5)[0])
                device = json.loads(host.stdout.readline())
                address = ":".join(map(str, device["endpoint"]))
                finder = FindSys(address=address, layout=root / "find.ini")
                windows.append(finder)
                finder.show()
                finder.refresh()
                self.wait(app, lambda: len(finder.rows) == 1)
                finder.table.selectRow(0)
                app.processEvents()
                discovered = finder.rows[0][1]
                self.assertEqual(str(discovered.identity), device["identity"])
                self.snapshot(finder, "findsys")

                admin = SysAdmin(address=address, expected=identity(discovered), layout=root / "admin.ini")
                windows.append(admin)
                admin.show()
                admin.key.setText(credentials["operator"])
                admin.connect_device()
                self.wait(app, lambda: admin.device is not None and admin.filtered.rowCount() > 0)

                project_root = root / 'authoring'
                project_root.mkdir()
                with patch("engineering.ui.qt_desktop.QFileDialog.getExistingDirectory",
                           return_value=str(project_root)):
                    admin.new_project()
                self.wait(app, lambda: admin.project_path is not None)
                project_spec = json.loads(admin.project_editor.toPlainText())
                project_spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                                    message='Intel', signal='Value')
                admin.project_editor.setPlainText(json.dumps(project_spec))
                admin.save_project()
                self.wait(app, lambda: not admin.pending)
                admin.build_project()
                self.wait(app, lambda: admin.project_result is not None)
                with patch("engineering.ui.qt_desktop.QInputDialog.getText",
                           return_value=('0204000000000000', True)):
                    admin.smoke_project()
                self.wait(app, lambda: 'native_output' in admin.project_report.toPlainText())
                self.assertEqual(json.loads(admin.project_report.toPlainText())['native_output'], 2)

                def choose(name):
                    row = next(node.descriptor for node in admin.model.nodes.values() if node.descriptor['name'] == name)
                    index = admin.filtered.mapFromSource(admin.model.index_for(row['object_id']))
                    admin.catalog.selectionModel().setCurrentIndex(index, QItemSelectionModel.ClearAndSelect |
                                                                   QItemSelectionModel.Rows)
                    return row['object_id']

                object_id = choose('Signal.Value1')
                admin.display_kind.setCurrentText('Graph')
                admin.add_selected_display()
                graph, = admin.registry.views.values()
                self.wait(app, lambda: graph.last or ' · ' in graph.status.text() and not graph.active)
                self.assertTrue(graph.active, graph.status.text())
                self.wait(app, lambda: '5.0' in graph.provenance.text() and len(graph.points) > 2)
                slow_id = choose('Signal.SlowSequence')
                admin.display_kind.setCurrentText('Numeric')
                admin.add_selected_display()
                numeric = list(admin.registry.views.values())[-1]
                self.wait(app, lambda: numeric.active and 'task 10' in numeric.provenance.text())
                self.assertEqual(graph.config.bindings, (object_id,))
                self.assertEqual(numeric.config.bindings, (slow_id,))
                self.assertNotEqual(graph.token, numeric.token)
                choose('Signal.Value0')
                admin.add_selected_display()
                self.assertIn('No compatible Catalog signal', admin.statusBar().currentMessage())
                self.assertEqual(len(admin.registry.views), 2)
                admin.splitDockWidget(graph.dock, numeric.dock, Qt.Orientation.Horizontal)
                admin.dbc_path.setText('tests/runtime/dbc/bus0.dbc')
                admin.dbc_message.setText('Intel')
                admin.dbc_signal.setText('Value')
                admin.validate_dbc()
                self.wait(app, lambda: 'Validated RX draft' in admin.dbc_result.toPlainText())
                admin.dbc_dock.raise_()
                app.processEvents()
                self.snapshot(admin, 'sysadmin-dbc')
                admin.record_dock.raise_()
                for kind, selected in (('Gauge', [slow_id]), ('Status', [object_id]), ('Table', [object_id, slow_id])):
                    extra = admin.create_display(DisplayConfig.create(kind, kind, selected))
                    extra.dock.show()
                    extra.start()
                    self.wait(app, lambda: len(extra.last) == len(selected))
                    admin.remove_display(extra.config.id)
                admin.recording_name.setText("desktop")
                admin.record_start()
                self.wait(app, lambda: admin.record_state.text() == "OPEN")
                bench = admin.workbench
                admin.workbench_dock.show()
                bench.search.setText("map")
                bench.parameters.setCurrentRow(0)
                self.wait(app, lambda: bench.snapshot is not None)
                bench.target.setText('desktop-baseline')
                bench.freeze()
                self.wait(app, lambda: 'desktop-baseline' in bench.dataset_log.toPlainText())
                bench.table.item(1, 1).setText("8")
                self.assertIn('pending', bench.state.text())
                bench.commit()
                self.wait(app, lambda: "CONFIRMED" in bench.state.text() and bench.snapshot['value']['values'][1][1] == 8)
                bench.load_object()
                self.wait(app, lambda: '"interpolation": "standard"' in bench.lookups.toPlainText())
                bench.compare()
                self.wait(app, lambda: '"changes"' in bench.dataset_log.toPlainText())
                self.assertEqual(bench.comparison['values'][1][1], 0)
                self.snapshot(bench, "calibration-workbench")
                bench.tabs.setCurrentIndex(2)
                app.processEvents()
                self.snapshot(bench, "calibration-active-cell")
                bench.tabs.setCurrentIndex(0)
                admin.workbench_dock.hide()
                self.wait(app, lambda: "7.0" in graph.provenance.text() and numeric.active)
                choose("Signal.Value1")
                admin.record_dock.raise_()
                admin.refresh_status()
                self.wait(app, lambda: "Logging  OPEN" in admin.summary.text())
                self.snapshot(admin, "sysadmin")

                reader = SysAdmin(address=address, layout=root / "reader.ini")
                windows.append(reader)
                reader.show()
                reader.key.setText(credentials["reader"])
                reader.connect_device()
                self.wait(app, lambda: reader.device is not None)
                reader.recording_name.setText("denied")
                reader.record_start()
                self.wait(app, lambda: "ACCESS_DENIED" in reader.statusBar().currentMessage())
                self.assertFalse((root / "recordings" / "denied").exists())

                graph.dock.hide()
                self.wait(app, lambda: not graph.active and numeric.active)
                graph_id = graph.config.id
                profile_path = root / 'Comparison.json'
                save_workspace(profile_path, admin.workspace('Comparison'))
                admin.load_profile(profile_path)
                views = admin.registry.views
                self.assertTrue(views[graph_id].dock.isHidden())
                self.assertTrue(all(not view.active for view in views.values()))
                legacy_layout = root / 'legacy-layout.toml'
                legacy_map = root / 'legacy-uuid-map.json'
                legacy_layout.write_text('[layout]\nschema_version = 1\nname = "Legacy test"\n'
                                         '[[widgets]]\nid = "first"\nchannel_id = "legacy-id"\nwidget_type = "gauge"\n')
                legacy_map.write_text(json.dumps({'legacy-id': object_id}))
                with patch('engineering.ui.qt_desktop.QFileDialog.getOpenFileName',
                           side_effect=[(str(legacy_layout), ''), (str(legacy_map), '')]), \
                        patch.object(QMessageBox, 'question', return_value=QMessageBox.Yes):
                    admin.import_legacy_live()
                imported, = admin.registry.views.values()
                self.assertEqual((imported.config.kind, imported.config.bindings, imported.active),
                                 ('Gauge', (object_id,), False))
                admin.record_status()
                self.wait(app, lambda: admin.record_state.text() == 'OPEN')
                admin.record_stop()
                self.wait(app, lambda: admin.record_state.text() == "COMPLETE")
                choose("Parameter.Gain")
                admin.cell_value.setText("3")
                admin.apply_cell()
                self.wait(app, lambda: not admin.pending)
                admin.inspect_parameter()
                self.wait(app, lambda: admin.parameter.toPlainText().strip() == "3.0")
                choose("curve")
                admin.coordinates.setText("1")
                admin.cell_value.setText("5")
                admin.apply_cell()
                self.wait(app, lambda: not admin.pending)
                admin.inspect_parameter()
                self.wait(app, lambda: "5.0" in admin.parameter.toPlainText())
                initial = sha256((BUILD / "generated_virtual_bindings.dataset.json").read_bytes()).hexdigest()
                admin.rollback_revision.setText(initial)
                admin.rollback_calibration()
                self.wait(app, lambda: initial in admin.calibration_result.text())
                def deploy(op):
                    with patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
                        admin.deploy(op)
                    self.wait(app, lambda: not admin.pending)
                    return json.loads(admin.deployment.toPlainText())

                first, second = (root / f"manifest-{index}.json" for index in range(2))
                for path, raw in zip((first, second), raw_manifests, strict=True):
                    path.write_bytes(raw.encode())
                for manifest, artifacts, generation in (
                        (first, fixed + [b"A"], 3), (second, [b"BB"], 4)):
                    admin.manifest.setText(str(manifest))
                    if manifest == first:
                        baseline = deploy("status")
                        admin.stage_project_bundle()
                        self.wait(app, lambda: not admin.pending)
                        self.assertIn("Missing or incomplete bundle component", admin.statusBar().currentMessage())
                        self.assertTrue(all(not row['received'] for row in deploy("stage").values()))
                        for artifact in artifacts:
                            (root / sha256(artifact).hexdigest()).write_bytes(artifact)
                        prefix = next(artifact for artifact in artifacts if len(artifact) > 1)
                        prefix_digest = sha256(prefix).hexdigest()
                        with admin.service.connect(admin.device, admin.credential) as client:
                            transferred = client.call("deploy-upload", manifest=manifest.read_text(),
                                                      digest=prefix_digest, offset=0, hex=prefix[:1].hex())
                        self.assertEqual(transferred['received'], 1)
                        admin.stage_project_bundle()
                        self.wait(app, lambda: not admin.pending)
                        staged = json.loads(admin.deployment.toPlainText())
                        self.assertIn("identity", staged)
                        self.assertTrue(all(row["state"] == "VERIFIED" for row in staged["components"].values()))
                        self.assertEqual(deploy("status"), baseline)
                    else:
                        self.assertTrue(deploy("stage"))
                        for index, artifact in enumerate(artifacts):
                            local = root / f"component-{index}"
                            local.write_bytes(artifact)
                            with patch("engineering.ui.qt_desktop.QFileDialog.getOpenFileName",
                                       return_value=(str(local), "")):
                                admin.upload()
                            self.wait(app, lambda: not admin.pending)
                            progress = json.loads(admin.deployment.toPlainText())
                            self.assertEqual(progress["received"], len(artifact))
                        self.assertIn("identity", deploy("validate"))
                    self.assertEqual(deploy("activate")["status"]["active_generation"], generation)
                admin.manifest.setText(str(first))
                self.assertEqual(deploy("rollback")["status"]["active_generation"], 5)
                admin.review_deployment()
                self.wait(app, lambda: 'matches_active' in admin.deployment.toPlainText())
                self.assertTrue(json.loads(admin.deployment.toPlainText())['matches_active'])
                stale_results = []
                admin.request('system-status', stale_results.append)
                admin.disconnect_device()
                self.wait(app, lambda: not admin.pending)
                self.assertEqual(stale_results, [])
                admin.close()
                self.wait(app, lambda: admin.closed)
                restored = SysAdmin(address=address, layout=root / "admin.ini")
                windows.append(restored)
                restored.show()
                app.processEvents()
                restored.load_profile(profile_path)
                restored_graph = restored.registry.views[graph_id]
                self.assertEqual(restored_graph.config.bindings, (object_id,))
                self.assertTrue(restored_graph.dock.isHidden())

                restored.key.setText(credentials["operator"])
                restored.connect_device()
                self.wait(app, lambda: restored.device is not None)
                restored.recording_name.setText("parallel")
                restored.record_selected()
                self.assertIn("Select recordable Catalog signals", restored.statusBar().currentMessage())
                for signal_id in (object_id, slow_id):
                    index = restored.filtered.mapFromSource(restored.model.index_for(signal_id))
                    restored.catalog.selectionModel().select(index, QItemSelectionModel.Select |
                                                              QItemSelectionModel.Rows)
                restored.record_interval.setValue(50)
                restored.record_selected()
                self.wait(app, lambda: restored.record_state.text() == "OPEN")
                restored.disconnect_device()

                inspection = SysInspect(address=address, layout=root / "inspect.ini")
                windows.append(inspection)
                inspection.show()
                inspection.remote_key.setText("invalid-operator-credential")
                inspection.refresh_remote()
                self.wait(app, lambda: "ACCESS_DENIED" in inspection.statusBar().currentMessage())
                self.assertEqual(inspection.remote_list.count(), 0)
                inspection.remote_key.setText(credentials["reader"])
                inspection.refresh_remote()
                self.wait(app, lambda: inspection.remote_list.count() == 2)
                sessions = {row['name']: index for index, row in enumerate(inspection.remote_rows)}
                inspection.remote_list.setCurrentRow(sessions['parallel'])
                self.assertFalse(inspection.remote_download.isEnabled())
                inspection.remote_list.setCurrentRow(sessions['desktop'])
                self.assertTrue(inspection.remote_download.isEnabled())
                selected_identity = inspection.remote_selection()['identity']
                downloaded = root / 'downloaded'
                with patch("engineering.ui.qt_inspect.QFileDialog.getExistingDirectory",
                           return_value=str(downloaded)):
                    inspection.remote_download.click()
                self.wait(app, lambda: isinstance(inspection.path, SessionRecording))
                self.assertEqual(str(inspection.path.session.identity), selected_identity)
                self.assertEqual(inspection.path.session.status, "COMPLETE")
                restored.key.setText(credentials["operator"])
                restored.connect_device()
                self.wait(app, lambda: restored.device is not None)
                restored.record_status()
                self.wait(app, lambda: not restored.pending)
                self.assertEqual(restored.record_state.text(), "OPEN")
                current = json.loads(restored.record_details.toPlainText())
                self.assertEqual(set(current["logging"]["sources"]), {object_id, slow_id})
                restored.record_stop()
                self.wait(app, lambda: restored.record_state.text() in {"COMPLETE", "INCOMPLETE"})
                stopped = json.loads(restored.record_details.toPlainText())
                self.assertEqual(stopped["dropped_observations"], 0)
                from services.session.library import open_session

                selected_session = open_session(root / "recordings" / "parallel")
                declaration = selected_session.manifest["context"]["logging_table"]
                self.assertEqual({row["object_id"] for row in declaration["selections"]}, {object_id, slow_id})
                self.assertTrue(all(row["interval_ns"] == 50_000_000 for row in declaration["selections"]))
                selected_samples = {}
                for entry in selected_session.manifest["segments"]:
                    data = Mdf(str(selected_session.segment(entry)), convert_after_read=False)
                    for name in ("Signal.Value1", "Signal.SlowSequence"):
                        if name in data:
                            selected_samples.setdefault(name, []).extend(data.get_channel_data(name))
                self.assertEqual(set(selected_samples), {"Signal.Value1", "Signal.SlowSequence"})
                self.assertEqual(set(selected_samples["Signal.Value1"]), {5.})
                self.assertTrue(all(value >= 0 for value in selected_samples["Signal.SlowSequence"]))

                recordings = sorted(downloaded.glob("segment_*.mf4"))
                independent = set()
                samples = {}
                for path in recordings:
                    recording = Mdf(str(path), convert_after_read=False)
                    if "Derived" in recording:
                        independent.update(map(float, recording.get_channel_data("Derived")))
                    for item in channels(path):
                        if item.name == "Derived":
                            samples[path] = display_series(path, item, 0, 60)[1]
                self.assertEqual(independent, {5., 7.})
                self.assertEqual({value for points in samples.values() for _, value in points}, {5., 7.})
                measurement = max(samples, key=lambda path: len(samples[path]))
                inspection.open_recording(measurement)
                self.wait(app, lambda: inspection.path is not None)
                measured = inspection.selected()[0]
                second = next(item for item in inspection.channels if item.name == "Derived.SourceNs")
                inspection.selector.item(inspection.channels.index(second)).setSelected(True)
                inspection.plot()
                self.wait(app, lambda: len(inspection.views) == 2)
                trace = inspection.views[measured]
                self.assertTrue(trace.points)
                self.assertTrue(all(value in {5., 7.} for _, value in trace.points))
                with MDF(measurement) as file:
                    signal = file.get(group=measured.group, index=measured.index)
                    raw = signal.samples[(signal.timestamps >= 0) & (signal.timestamps <= 60)]
                inspection.analyse()
                self.wait(app, lambda: "Average" in inspection.statistics.toPlainText())
                statistics = inspection.statistics.toPlainText()
                self.assertIn(f"Samples  {len(raw):,}", statistics)
                self.assertIn(f"Maximum  {float(max(raw))}", statistics)
                plot_rect = trace.plot_bounds().toRect()
                QTest.mouseClick(trace, Qt.MouseButton.LeftButton, pos=plot_rect.center())
                self.wait(app, lambda: "record" in inspection.cursor_values.toPlainText())
                original = trace.window
                changed = original.zoom(0, .5)
                inspection.change_window(measured, changed)
                self.wait(app, lambda: inspection.views[second].window == changed)
                inspection.linked.setChecked(False)
                inspection.change_window(measured, original)
                self.wait(app, lambda: trace.window == original)
                self.assertEqual(inspection.views[second].window, changed)
                inspection.y_min.setText("0")
                inspection.y_max.setText("10")
                inspection.y_reference.setText("5")
                inspection.apply_axis()
                self.assertEqual(trace.axis.reference, 5)
                self.assertIsNone(inspection.views[second].axis.reference)
                plotted_stamps = [stamp for stamp, value in samples[measurement] if value == value]
                inspection.start.setText(format_number(min(plotted_stamps)))
                inspection.end.setText(format_number(max(plotted_stamps)))
                inspection.linked.setChecked(True)
                self.wait(app, lambda: not inspection.busy)
                inspection.plot()
                self.wait(app, lambda: not inspection.busy)
                trace = inspection.views[measured]
                QTest.mouseClick(trace, Qt.MouseButton.LeftButton, pos=trace.plot_bounds().toRect().center())
                self.wait(app, lambda: not inspection.busy)
                inspection.analyse()
                self.wait(app, lambda: not inspection.busy)
                self.snapshot(inspection, "sysinspect")
                from contextlib import closing
                import socket
                from engineering.sysinspect.sources import LiveRecording

                inspection.open_recording(downloaded)
                self.wait(app, lambda: isinstance(inspection.path, SessionRecording))
                from fractions import Fraction
                captured = [part[3] for part in inspection.path.parts[inspection.selected()[0]]]
                inspection.start.setText(format_number(Fraction(min(part[0] for part in captured), 10**9)))
                inspection.end.setText(format_number(Fraction(max(part[1] for part in captured), 10**9)))
                inspection.plot()
                self.wait(app, lambda: bool(inspection.views))
                inspection.analyse()
                self.wait(app, lambda: 'Average' in inspection.statistics.toPlainText())
                self.snapshot(inspection, 'sysinspect-session')
                with closing(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) as probe:
                    probe.bind(('127.0.0.1', 0))
                    port = probe.getsockname()[1]
                inspection.configure_live(tuple(device['endpoint']), credentials['reader'], [object_id],
                                          group='239.42.10.14', port=port, interface='127.0.0.1')

                def choose_live(picker):
                    available = {picker.channels.item(i).data(Qt.ItemDataRole.UserRole): picker.channels.item(i)
                                 for i in range(picker.channels.count())}
                    for signal_id in (object_id, slow_id):
                        available[signal_id].setSelected(True)
                    return QDialog.DialogCode.Accepted

                with patch.object(LiveChannelPicker, 'exec', choose_live):
                    inspection.remote_live.click()
                    self.wait(app, lambda: isinstance(inspection.path, LiveRecording))
                self.assertEqual(set(inspection.path.relay.descriptor['objects']), {object_id, slow_id})
                self.wait(app, lambda: all(len(inspection.path.rows[signal_id]) >= 2
                                           for signal_id in (object_id, slow_id)))
                live_points = inspection.path.rows[object_id]
                inspection.selector.setCurrentRow(next(i for i, channel in enumerate(inspection.channels)
                                                       if channel.name == 'Signal.Value1'),
                                                   QItemSelectionModel.ClearAndSelect)
                inspection.start.setText(format_number(live_points[0].stamp))
                inspection.end.setText(format_number(live_points[-1].stamp + Fraction(1, 4)))
                inspection.plot()
                self.wait(app, lambda: bool(inspection.views))
                self.snapshot(inspection, 'sysinspect-live')
                inspection.pin_selected()
                pinned, = inspection.pins
                self.wait(app, lambda: bool(pinned.points))
                from threading import Event
                from engineering.sysinspect.download import download

                allowed = Event()

                def delayed_download(*args):
                    if not allowed.wait(5):
                        raise RuntimeError("Test download did not resume")
                    return download(*args)

                inspection.remote_list.setCurrentRow(sessions['desktop'])
                previous = inspection.path.rows[object_id][-1].record
                with patch("engineering.ui.qt_inspect.download", delayed_download), \
                        patch("engineering.ui.qt_inspect.QFileDialog.getExistingDirectory",
                              return_value=str(root / 'live-download')):
                    try:
                        inspection.remote_download.click()
                        self.assertTrue(inspection.remote_busy)
                        self.wait(app, lambda: inspection.live.rows[object_id][-1].record > previous)
                    finally:
                        allowed.set()
                    self.wait(app, lambda: isinstance(inspection.path, SessionRecording))
                self.assertIsNotNone(inspection.live)
                inspection.release_pin(pinned)
                self.wait(app, lambda: inspection.live is None)
            finally:
                for window in windows:
                    window.close()
                self.wait(app, lambda: all(window.closed for window in windows))
                host.terminate()
                host.wait(timeout=5)
                host.stdout.close()
            self.assertEqual(host.returncode, 0)
