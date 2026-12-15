from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engineering.sysadmin.project import build, create, smoke
from services.deployment.manifest import DeploymentManifest


class ProjectBuilder(unittest.TestCase):
    def test_edit_build_and_run_actual_native_source(self):
        with TemporaryDirectory() as folder:
            project = create(folder)
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value', gain=2)
            project.write_text(json.dumps(spec))
            first = build(project)
            raw = Path(first['manifest']).read_bytes()
            manifest = DeploymentManifest.parse(raw)
            _, firmware, (descriptor,) = manifest.components[0]
            artifacts = Path(first['manifest']).parent
            config = (artifacts / descriptor).read_bytes()
            self.assertEqual(sha256(config).hexdigest(), descriptor)
            self.assertEqual(config, (artifacts / 'project-config.json').read_bytes())
            descriptor_data = json.loads(config)
            self.assertEqual(descriptor_data['firmware'], 'sha256:' + firmware)
            self.assertEqual(descriptor_data['bindings']['catalog_sha256'], manifest.catalog)
            self.assertEqual(descriptor_data['rx_route']['identifier'], 801)
            self.assertIs(descriptor_data['can_tx'], False)
            self.assertEqual(smoke(first['executable'], '0204000000000000'), 4)
            spec['gain'] = 4
            project.write_text(json.dumps(spec))
            second = build(project)
            self.assertEqual(smoke(second['executable'], '0204000000000000'), 8)
            self.assertNotEqual(first['identity'], second['identity'])


    def test_running_authored_project_calibrates_and_records_without_recompile(self):
        from struct import unpack
        from uuid import uuid4

        from mdfreader import Mdf

        from engineering.common.session import EngineeringSession
        from engineering.sysadmin.project_process import open_local_project
        from services.calibration.local import LocalCalibration
        from services.capture.raw import RawFrame
        from services.mdf.segment_writer import SegmentWriter, Window

        with TemporaryDirectory() as folder:
            root = Path(folder)
            project = create(root)
            source = root / 'app.c'
            source.write_text(source.read_text().replace('value *= gain;', 'value = value * gain + 3;'))
            spec = json.loads(project.read_bytes())
            spec.update(dbc=str(Path('tests/runtime/dbc/bus0.dbc').resolve()),
                        message='Intel', signal='Value', gain=2, period_ns=20_000_000)
            project.write_text(json.dumps(spec))
            bundle = build(project)
            artifacts = Path(bundle['manifest']).parent
            executable = Path(bundle['executable'])
            original = sha256(executable.read_bytes()).hexdigest()
            payload = bytes.fromhex('0204000000000000')
            events = []
            allow = lambda actor, action, _: actor == 'operator' or action.lower() in {'open', 'read'}
            with open_local_project(bundle['manifest']) as (runtime, initial):
                calibration = LocalCalibration(runtime.catalog, initial, runtime,
                                               authorize=allow, journal=events.append)
                operator = EngineeringSession('operator', calibration=calibration, authorize=allow)
                reader = EngineeringSession('reader', calibration=calibration, authorize=allow)
                rows = [runtime.frame(payload), runtime.frame(payload)]
                with self.assertRaises(PermissionError):
                    reader.stage_scalar(uuid4(), initial.identity, runtime.gain, 4, rows[-1].dispatch_ns)
                tx = uuid4()
                boundary = rows[-1].dispatch_ns
                operator.stage_scalar(tx, initial.identity, runtime.gain, 4, boundary)
                operator.prepare(tx, boundary)
                rows.append(runtime.frame(payload))
                operator.activate_at_boundary(tx, rows[-1].dispatch_ns)
                rows.extend(runtime.frame(payload) for _ in range(2))
                updated = calibration.active
                self.assertEqual(runtime.revision(), updated.identity)

            self.assertEqual(sha256(executable.read_bytes()).hexdigest(), original)
            self.assertEqual([row.commit for row in rows], [1, 2, 3, 4, 5])
            self.assertEqual([row.dispatch_ns for row in rows], [i * 20_000_000 for i in range(1, 6)])
            self.assertEqual([row.parameter_revision.hex() for row in rows],
                             [initial.identity] * 3 + [updated.identity] * 2)
            values = [unpack('<d', row.bits.to_bytes(8, 'little'))[0] for row in rows]
            self.assertEqual(values, [7, 7, 7, 11, 11])
            self.assertEqual(events[-1].phase, 'COMMIT')
            recording = root / 'recording'
            writer = SegmentWriter(recording, {rows[0].slot: 'App.Output'},
                                   catalog=runtime.catalog, datasets=(initial, updated), dataset_group=uuid4())
            raw = tuple(RawFrame(row.boot.hex(), 0, index, 0, row.source_ns, row.dispatch_ns,
                                 1, payload, False, False, 801, 8)
                        for index, row in enumerate(rows, 1))
            self.assertTrue(writer.submit(Window(tuple(rows), raw, end_ns=rows[-1].dispatch_ns)))
            self.assertEqual(writer.close()['status'], 'COMPLETE')
            data = Mdf(str(next(recording.glob('*.mf4'))), convert_after_read=False)
            self.assertEqual(list(data.get_channel_data('App.Output')), values)
            self.assertEqual([bytes(item)[:8] for item in data.get_channel_data('CAN_DataFrame.DataBytes')],
                             [payload] * 5)

            executable.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'failed verification'):
                with open_local_project(artifacts / 'manifest.json'):
                    self.fail('modified executable was accepted')
