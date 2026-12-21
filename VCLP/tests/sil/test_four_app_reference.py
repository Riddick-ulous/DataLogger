"""End-to-end four native applications, CAN acceptance, faults and MDF."""
from contextlib import suppress
from hashlib import sha256
import json
from os import environ
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from simulation.virtual_ecu.reference_deployment import ReferencePackage
from simulation.virtual_ecu.reference_native import NativeVehicle, open_native
from simulation.virtual_ecu.reference_sil import MS, SECOND, TRIGGER_NS, authorized, run
from simulation.transports.virtual_can import BusProfile, VirtualCan
from core.can.frame import CanFrame
from services.session.library import open_session

BUILD = Path(environ.get('VCLP_REFERENCE_BUILD', 'build/host'))


@unittest.skipUnless((BUILD / 'vclp_reference_vehicle').is_file(), 'four-app host build required')
class FourAppReference(unittest.TestCase):
    def test_selective_checkpoint_rollback_and_failed_start_recovery(self):
        design = json.loads((BUILD / 'reference.profile.json').read_text())
        package = ReferencePackage(BUILD, design)
        with TemporaryDirectory() as parent, open_native(BUILD) as process:
            root = Path(parent)
            native = NativeVehicle(process, ['1'*32, '2'*32], design['apps'])
            service = package.service(root, native, 'operator', authorized)
            for variant in package.bundles:
                package.stage(service, variant)
            service.session.activate_deployment(package.raw)
            before = [native.step(core, 0)[0] for core in range(4)]
            self.assertEqual(native.dynamics_state()[:2], (1, 1))
            with self.assertRaisesRegex(ValueError, 'state schema'):
                service.session.activate_deployment(package.bundles[3])
            self.assertEqual(native.deployment_status()[0], 1)

            service.session.activate_deployment(package.bundles[1])
            self.assertEqual(native.dynamics_state()[:2], (2, 1))
            traction, _ = native.step(1, design['apps'][1]['period_ns'])
            dynamics, _ = native.step(0, design['apps'][0]['period_ns'])
            self.assertEqual((dynamics.generation, dynamics.source_seq), (2, 2))
            self.assertEqual((traction.generation, traction.commit), (1, before[1].commit + 1))
            service.session.rollback_deployment(package.raw)
            self.assertEqual(native.dynamics_state()[:2], (3, 2))

            with self.assertRaisesRegex(RuntimeError, 'fault'):
                service.session.activate_deployment(package.bundles[2])
            self.assertEqual(native.deployment_status(), (4, (101, 102, 103)))
            self.assertEqual(service.session.deployment()['state'], 'IN_DOUBT')
            self.assertEqual(native.step(0, 20*MS), (None, None))
            # Recreate the control owner while the native owner survives.
            reloaded = package.service(root, native, 'operator', authorized)
            reloaded.session.recover_deployment(package.raw)
            self.assertEqual(native.dynamics_state()[:2], (5, 2))
            self.assertEqual(native.applications(), (5, ((5, 0, 1), (1, 0, 1), (1, 0, 1), (1, 0, 1))))
            self.assertEqual(reloaded.session.deployment()['active_generation'], 5)
            process.stdin.close()

    def test_reference_deployment_resumes_staging_and_admits_native_readback(self):
        design = json.loads((BUILD / 'reference.profile.json').read_text())
        package = ReferencePackage(BUILD, design)
        with TemporaryDirectory() as parent, open_native(BUILD) as process:
            root = Path(parent)
            native = NativeVehicle(process, ['1'*32, '2'*32], design['apps'])
            service = package.service(root, native, 'operator', authorized)
            digest = package.manifest.catalog
            service.upload(package.raw, digest, 0, package.blobs[digest][:16])
            with self.assertRaises((FileNotFoundError, ValueError)):
                service.session.validate_deployment(package.raw)
            self.assertEqual(native.deployment_status(), (0, ()))
            service = package.service(root, native, 'operator', authorized)
            self.assertEqual(service.transfer_status(package.raw)[digest]['received'], 16)
            package.stage(service)
            incompatible = json.loads(package.raw)
            incompatible['abi']['major'] += 1
            with self.assertRaisesRegex(ValueError, 'hardware, Catalog or ABI'):
                service.session.validate_deployment(json.dumps(incompatible).encode())
            reader = package.service(root, native, 'reader', authorized)
            with self.assertRaises(PermissionError):
                reader.session.activate_deployment(package.raw)
            report = service.describe_resources(package.raw)
            self.assertTrue(report['admitted'])
            service.session.activate_deployment(package.raw)
            self.assertEqual(native.deployment_status(), (1, (100, 101, 102, 103)))
            with self.assertRaisesRegex(ValueError, 'generation is already running'):
                service.session.activate_deployment(package.raw)
            self.assertEqual(reader.session.deployment()['state'], 'COMMITTED')
            self.assertEqual(native.revision(), package.dataset)
            native.process.stdin.close()

    def test_owner_interruption_after_four_app_start_remains_in_doubt(self):
        design = json.loads((BUILD / 'reference.profile.json').read_text())
        package = ReferencePackage(BUILD, design)
        with TemporaryDirectory() as parent, open_native(BUILD) as process:
            root = Path(parent)
            native = NativeVehicle(process, ['1'*32, '2'*32], design['apps'])
            service = package.service(root, native, 'operator', authorized)
            package.stage(service)
            readback = service.runtime.verify

            def interrupted(manifest):
                self.assertEqual(native.deployment_status(), (1, (100, 101, 102, 103)))
                process.kill()
                process.wait(timeout=5)
                return readback(manifest)

            with patch.object(service.runtime, 'verify', side_effect=interrupted):
                with self.assertRaises((BrokenPipeError, RuntimeError)):
                    service.session.activate_deployment(package.raw)
            with suppress(BrokenPipeError):
                process.stdin.close()
            with open_native(BUILD) as restarted:
                new_owner = NativeVehicle(restarted, ['3'*32, '4'*32], design['apps'])
                reloaded = package.service(root, new_owner, 'operator', authorized)
                self.assertEqual(reloaded.session.deployment()['state'], 'IN_DOUBT')
                self.assertEqual(reloaded.session.deployment()['target'], package.manifest.identity)
                with self.assertRaisesRegex(RuntimeError, 'incarnation changed'):
                    reloaded.session.reconcile_deployment(package.raw)
                self.assertIsNone(reloaded.session.deployment()['active'])
                restarted.stdin.close()

    def test_selective_owner_loss_cannot_reconcile_on_reused_boot_labels(self):
        design = json.loads((BUILD / 'reference.profile.json').read_text())
        package = ReferencePackage(BUILD, design)
        boots = ['1'*32, '2'*32]
        with TemporaryDirectory() as parent, open_native(BUILD) as process:
            root = Path(parent)
            native = NativeVehicle(process, boots, design['apps'])
            service = package.service(root, native, 'operator', authorized)
            package.stage(service)
            package.stage(service, 1)
            service.session.activate_deployment(package.raw)
            native.step(0, 0)
            target = package.bundles[1]

            def interrupted(_):
                self.assertEqual(native.dynamics_state()[:2], (2, 1))
                process.kill()
                process.wait(timeout=5)
                raise ConnectionError('Native owner lost before verification')

            with patch.object(service.runtime, 'verify', side_effect=interrupted):
                with self.assertRaises(ConnectionError):
                    service.session.activate_deployment(target)
            with open_native(BUILD) as restarted:
                # The scenario boot labels are deterministic. The owner nonce
                # still changes and prevents reconciliation from a replacement process.
                new_owner = NativeVehicle(restarted, boots, design['apps'])
                reloaded = package.service(root, new_owner, 'operator', authorized)
                status = reloaded.session.deployment()
                self.assertEqual((status['state'], status['active_generation'], status['active']),
                                 ('IN_DOUBT', 1, package.manifest.identity))
                with self.assertRaisesRegex(RuntimeError, 'incarnation changed'):
                    reloaded.session.reconcile_deployment(target)
                with self.assertRaisesRegex(RuntimeError, 'incarnation changed'):
                    reloaded.session.recover_deployment(package.raw)
                legacy = {key: value for key, value in status.items() if key != 'target_incarnation'}
                (root / 'state.json').write_text(json.dumps(legacy))
                with self.assertRaisesRegex(RuntimeError, 'incarnation unrecorded'):
                    reloaded.session.reconcile_deployment(target)
                self.assertEqual(reloaded.session.deployment()['state'], 'IN_DOUBT')
                restarted.stdin.close()

    def test_connected_peer_loss_duplicate_and_reorder_are_visible_in_native_recording(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as parent:
            root = Path(parent)
            result = run(BUILD, root, 42, full_window=True, network=True, network_faults=True)
            self.assertEqual(len(result['commits']), 4 * 121)
            self.assertEqual({row['core'] for row in result['commits']}, {0, 1, 2, 3})
            boots = {event['node']: event['boot_id'] for event in result['wire'] if event['kind'] == 'boot'}
            self.assertEqual(len(set(boots.values())), 3)
            self.assertTrue(all(row['boot'] == boots[row['node']] for row in result['commits']))
            self.assertTrue(any(event.get('reason') == 'injected_loss' for event in result['wire']))
            self.assertGreater(sum(peer['rejected'] for peer in result['peer_network_faults']), 0)
            self.assertGreater(sum(peer['missing_sequences'] for peer in result['peer_network_faults']), 0)
            closed = open_session(root / 'download')
            self.assertEqual(closed.status, 'COMPLETE')
            self.assertEqual(closed.manifest['context']['boot'], boots[0])
            channel = 'Reference.Energy.PowerLimit.Quality'
            quality = []
            for entry in closed.manifest['segments']:
                recording = Mdf(str(closed.segment(entry)), convert_after_read=False)
                if channel in recording:
                    quality.extend(map(int, recording.get_channel_data(channel)))
            self.assertEqual(len(quality), 121)
            self.assertTrue(any(not value & 1 for value in quality))
            self.assertTrue(quality[-1] & 1)

    def test_60_second_trigger_windows_and_active_download_verify_all_native_rows(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as parent:
            root = Path(parent)
            result = run(BUILD, root, 42, full_window=True, network=True, multicast=True)
            remote = result['remote']
            self.assertEqual((remote['sessions'], remote['reader_write'], remote['activation'], remote['stop']),
                             (2, 'ACCESS_DENIED', 'APPLIED', 'COMPLETE'))
            self.assertEqual(remote['catalog'], result['catalog'])
            self.assertEqual(remote['deployment'], result['deployment'])
            self.assertEqual(remote['measurements']['0'], {'samples': 4, 'dropped': 0})
            self.assertGreater(remote['measurements'][str(59*SECOND)]['dropped'], 0)
            self.assertEqual(remote['status_during_recording']['health']['logging'], 'OPEN')
            live = open_session(root / 'active-download')
            closed = open_session(root / 'download')
            self.assertEqual((live.identity, live.status), (closed.identity, 'INCOMPLETE'))
            self.assertEqual(closed.status, 'COMPLETE')
            self.assertEqual(closed.manifest['context']['deployment'], result['deployment']['active'])
            self.assertEqual(closed.manifest['catalog_sha256'], result['catalog'])
            event = closed.metadata['retention']['events']['reference-drive']
            self.assertEqual((event['start_ns'], event['available_from_ns'], event['available_through_ns'],
                              event['end_ns'], event['status']), (0, 0, 2*TRIGGER_NS, 2*TRIGGER_NS, 'AVAILABLE'))
            self.assertEqual(len(result['commits']), 4 * 121)
            active = result['active_download']
            self.assertEqual(active['resumed_prefix_bytes'], 12)
            self.assertEqual(active['reader_leases_after_transfer'], 0)
            self.assertEqual(active['recorded_through_before_release'], TRIGGER_NS + 2*SECOND)
            self.assertTrue(all(b > a for a, b in zip(active['commits_at_first_read'],
                                                        active['commits_before_release'])))
            self.assertEqual(live.metadata['retention']['confirmed_through_ns'], TRIGGER_NS + SECOND)

            names = ('Reference.Dynamics.Sideslip', 'Reference.Traction.TorqueLimit',
                     'Reference.Thermal.CoolingRequest', 'Reference.Energy.PowerLimit')
            fields = ('Commit', 'Release', 'DispatchNs', 'Quality', 'SourceNs', 'SourceSeq', 'Generation',
                      'Domain', 'Node', 'Core', 'Task', 'Epoch')
            keys = ('commit', 'release', 'time_ns', 'quality', 'source_ns', 'seq', 'generation',
                    'domain', 'node', 'core', 'task', 'epoch')
            expected = {(row['core'], row['time_ns']): row for row in result['commits']}
            for entry in closed.manifest['segments']:
                recording = Mdf(str(closed.segment(entry)), convert_after_read=False)
                for core, name in enumerate(names):
                    if name not in recording:
                        continue
                    channels = (name, *(f'{name}.{field}' for field in fields),
                                *(f'{name}.Boot{i}' for i in (0, 8)),
                                *(f'{name}.ParameterRevision{i}' for i in range(0, 32, 8)))
                    for value, *encoded in zip(*(recording.get_channel_data(field) for field in channels)):
                        row = expected.pop((core, int(encoded[2])))
                        self.assertEqual(float(value).hex(), row['value'].hex())
                        self.assertEqual(tuple(map(int, encoded[:len(fields)])), tuple(row[key] for key in keys))
                        context = [int(bits).to_bytes(8, 'big') for bits in encoded[len(fields):]]
                        self.assertEqual(b''.join(context[:2]).hex(), row['boot'])
                        self.assertEqual(b''.join(context[2:]).hex(), row['revision'])
            self.assertFalse(expected)

    def test_selective_connected_recording_across_replacement_and_recovery(self):
        from core.diagnostics.events import RECORD
        from engineering.sysinspect.session_recording import SessionRecording
        from mdfreader import Mdf
        from struct import unpack

        with TemporaryDirectory() as parent:
            root = Path(parent)
            result = run(BUILD, root, 42, full_window=True, network=True, multicast=True, selective=True)
            transitions = result['selective_transitions']
            self.assertEqual([row['apps'][0][0] for row in transitions], [1, 2, 3, 4, 5, 6, 6, 7])
            self.assertEqual([row['deployment']['state'] for row in transitions],
                             ['COMMITTED']*3 + ['IN_DOUBT', 'COMMITTED', 'IN_DOUBT', 'COMMITTED', 'COMMITTED'])
            for row in transitions:
                self.assertEqual(row['apps'][1:], ((1, 0, 1),)*3)
                self.assertEqual(row['dataset'], result['final_revision'])
                if row['checkpoint'] and row['checkpoint']['restored'] and row['operation'] != 'verify':
                    self.assertEqual(row['state'][1], row['checkpoint']['value'])
            for before, after in zip(transitions, transitions[1:]):
                for core, period in ((1, 5*MS), (2, 100*MS), (3, 50*MS)):
                    releases = ((after['time_ns'] - 1)//period - (before['time_ns'] - 1)//period)
                    self.assertEqual(after['commit_counts'][core] - before['commit_counts'][core], releases)

            expected = {(row['core'], row['time_ns']): row for row in result['commits']}
            self.assertEqual(len(expected), 483)
            self.assertNotIn((0, 45*SECOND), expected)
            self.assertEqual(expected[3, 45*SECOND]['quality'], 2)
            for second, generation, multiplier in ((31, 2, 2.0), (41, 3, 1.0), (47, 5, 1.0),
                                                    (62, 6, 2.0), (64, 7, 1.0)):
                sample = expected[0, second*SECOND]
                self.assertEqual((sample['generation'], sample['quality'] & 3), (generation, 1))
                original, = unpack('<d', sample['original']['effective_bits'].to_bytes(8, 'little'))
                self.assertGreater(original, 0)
                self.assertEqual(sample['original']['effective_quality'] & 3, 1)
                self.assertEqual(sample['value'], (original / 10.0) * multiplier * 1.5)
                self.assertEqual(expected[3, second*SECOND]['quality'] & 3, 1)
                self.assertGreater(result['sysinspect'][f'Reference.Dynamics.Sideslip [generation {generation}]']['count'], 0)
            closed = open_session(root / 'download')
            self.assertEqual(closed.status, 'COMPLETE')
            self.assertEqual(result['trigger'], 'AVAILABLE')
            self.assertEqual(open_session(root / 'active-download').identity, closed.identity)
            self.assertEqual(result['active_download']['resumed_complete_artifacts'], 2)
            self.assertTrue(result['active_download']['changed_snapshot_rejected'])
            names = ('Reference.Dynamics.Sideslip', 'Reference.Traction.TorqueLimit',
                     'Reference.Thermal.CoolingRequest', 'Reference.Energy.PowerLimit')
            fields = ('Commit', 'Release', 'DispatchNs', 'Quality', 'SourceNs', 'SourceSeq', 'Generation')
            keys = ('commit', 'release', 'time_ns', 'quality', 'source_ns', 'seq', 'generation')
            for entry in closed.manifest['segments']:
                recording = Mdf(str(closed.segment(entry)), convert_after_read=False)
                for core, name in enumerate(names):
                    if name not in recording:
                        continue
                    channels = (name, *(f'{name}.{field}' for field in fields),
                                *(f'{name}.ParameterRevision{i}' for i in range(0, 32, 8)))
                    for value, *encoded in zip(*(recording.get_channel_data(field) for field in channels)):
                        row = expected.pop((core, int(encoded[2])))
                        self.assertEqual(float(value).hex(), row['value'].hex())
                        self.assertEqual(tuple(map(int, encoded[:len(fields)])), tuple(row[key] for key in keys))
                        revision = b''.join(int(word).to_bytes(8, 'big') for word in encoded[len(fields):])
                        self.assertEqual(revision.hex(), row['revision'])
            self.assertFalse(expected)

            changes = [RECORD.unpack(payload) for _, name, payload in SessionRecording(root / 'download').event_records()
                       if name == 'System.Event.RecordV1' and RECORD.unpack(payload)[2] == 14]
            self.assertEqual([(event[7], event[16].hex()) for event in changes],
                             [(row['time_ns'], row['manifest_sha256']) for row in transitions])
            for event in changes:
                digest = event[16]
                artifact = (root / 'download' / f'deployment-{digest.hex()}.json').read_bytes()
                self.assertEqual(sha256(artifact).digest(), digest)

    def test_equal_seed_and_independent_native_timing_fault_and_mdf_evidence(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as parent:
            root = Path(parent)
            result = run(BUILD, root / 'first', 42)
            self.assertEqual(result, run(BUILD, root / 'repeat', 42, multicast=True))
            self.assertTrue(result['admission']['admitted'])
            self.assertEqual(result['admission']['physical_timing'], 'UNKNOWN')
            commits = {(row['core'], row['time_ns']): row for row in result['commits']}
            self.assertEqual([sum(row['core'] == i for row in result['commits']) for i in range(4)],
                             [45, 91, 5, 10])
            self.assertNotIn((0, 190*MS), commits)
            self.assertEqual(result['native_tx_diagnostics'][0]['deadline_misses'], 1)
            timed_out = [row for row in result['can'] if row['state'] == 'SENT' and row['bus'] == 0
                         and row['request']['requested_ns'] == 190*MS
                         and row['request']['application_request_id'] == 20]
            self.assertEqual(len(timed_out), 1)
            self.assertEqual(commits[2, 300*MS]['quality'], 2)  # invalid native sensor.
            self.assertEqual(commits[2, 400*MS]['quality'], 1)  # actual recovery on a later release.
            self.assertEqual(commits[1, 240*MS]['quality'], 2)  # remote input invalidated at partition.
            self.assertEqual(commits[1, 405*MS]['quality'], 1)  # fresh mirrored thermal output.
            self.assertEqual(commits[3, 250*MS]['quality'], 65)  # locally substituted input.
            self.assertEqual(commits[0, 230*MS]['value'], 1.5)
            self.assertEqual(commits[0, 230*MS]['original']['quality'], 1)
            self.assertEqual(commits[0, 230*MS]['original']['override_id'], 1)
            encoding = int.from_bytes(pack('<d', 10.0), 'little')
            self.assertEqual(commits[0, 230*MS]['original']['effective_bits'], encoding)
            self.assertEqual(commits[0, 230*MS]['original']['effective_quality'], 65)
            self.assertEqual(commits[0, 230*MS]['revision'], result['final_revision'])
            self.assertGreater(result['native_tx_diagnostics'][1]['bus_off'], 0)  # controller rejects at bus-off.
            self.assertTrue(all(result['native_tx_diagnostics'][i]['accepted'] > 0 for i in range(4)))
            self.assertEqual(sorted(result['historical_revisions']),
                             sorted((result['initial_revision'], result['final_revision'])))
            self.assertEqual(result['capture']['status'], 'INCOMPLETE')  # Post trigger exceeds short run.
            self.assertTrue(all(count == 0 for key, count in result['capture'].items() if key.startswith('dropped_')))

            expected = []
            for item in result['can']:
                if item['state'] == 'SENT' and item['request']['application_request_id'] is not None:
                    request = item['request']
                    self.assertEqual(request['generation'], 1)
                    self.assertGreaterEqual(item['time_ns'], request['requested_ns'])
                    expected.append((item['bus'], request['application_request_id'],
                                     request['frame']['payload'], item['time_ns']))
            session = open_session(root / 'first' / 'download')
            observed = []
            effective = {}
            for entry in session.manifest['segments']:
                recording = Mdf(str(session.segment(entry)), convert_after_read=False)
                prefix = 'Reference.Dynamics.Sideslip.'
                if prefix + 'EffectiveInputBits' in recording:
                    fields = ('DispatchNs', 'EffectiveInputBits', 'EffectiveInputQuality')
                    effective.update((int(stamp), (int(bits), int(quality))) for stamp, bits, quality
                                     in zip(*(recording.get_channel_data(prefix + name) for name in fields)))
                names = ('Dir', 'BusChannel', 'TxRequestId', 'DataBytes', 'ReceiveNs')
                if 'CAN_DataFrame.Dir' in recording:
                    fields = [recording.get_channel_data('CAN_DataFrame.' + name) for name in names]
                    observed.extend((int(bus), int(identity), bytes(payload)[:8], int(stamp))
                                    for tx, bus, identity, payload, stamp in zip(*fields) if tx)
            self.assertEqual(observed, expected)
            self.assertEqual(effective[230*MS], (encoding, 65))
            self.assertEqual(len(result['sysinspect']), 4)
            self.assertGreater(result['sysinspect']['Reference.Traction.TorqueLimit']['missing'], 0)

    def test_backend_generation_revokes_queued_requests_without_undoing_inflight(self):
        frame = CanFrame(5, bytes(8), 8)
        can = VirtualCan(0, [BusProfile(1_000_000, 4_000_000, 4)], {(0, 5, False): 'app'})
        can.bind_generation('app', 1)
        can.submit(0, 'app', frame, 0, MS, generation=1, application_request_id=9)
        can.submit(0, 'app', frame, 1000, MS, generation=1, application_request_id=10)
        self.assertEqual(list(can.advance(0)), [])
        revoked, = can.bind_generation('app', 2)
        self.assertEqual((revoked.state, revoked.request.application_request_id), ('STALE', 10))
        self.assertEqual(can.submit(0, 'app', frame, 0, MS, generation=1).state, 'STALE')
        sent, = can.advance(MS)
        self.assertEqual((sent.state, sent.rx, sent.request.application_request_id), ('SENT', 'RX_STALE', 9))
