"""End-to-end four native applications, CAN acceptance, faults and MDF."""
from os import environ
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
import unittest

from simulation.virtual_ecu.reference_sil import MS, run
from simulation.transports.virtual_can import BusProfile, VirtualCan
from core.can.frame import CanFrame
from services.session.library import open_session

BUILD = Path(environ.get('VCLP_REFERENCE_BUILD', 'build/host'))


@unittest.skipUnless((BUILD / 'vclp_reference_vehicle').is_file(), 'four-app host build required')
class FourAppReference(unittest.TestCase):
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
