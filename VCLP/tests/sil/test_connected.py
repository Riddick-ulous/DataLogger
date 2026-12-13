import unittest
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory
from uuid import UUID

from engineering.cli.__main__ import open_host
from engineering.common.session import EngineeringSession
from engineering.sysinspect.session_recording import SessionRecording
from simulation.virtual_ecu.connected_sil import INPUT, run


BUILD = Path('build/host')


@unittest.skipUnless((BUILD / 'vclp_virtual_runtime').is_file(), 'native host required')
class ConnectedSil(unittest.TestCase):
    def test_seed_repeats_and_mdf_proves_native_io_calibration_and_original(self):
        from mdfreader import Mdf

        with TemporaryDirectory() as directory:
            first = Path(directory) / 'first'
            result = run(BUILD, first, 42)
            self.assertEqual(result, run(BUILD, Path(directory) / 'second', 42))
            values = [5, 4, 10, 8.5, 4, 13]
            self.assertEqual([row['value'] for row in result['observations']], values)
            self.assertEqual([row['commit'] for row in result['observations']], list(range(1, 7)))
            self.assertEqual([row['quality'] for row in result['observations']], [1, 65, 65, 65, 65, 1])
            self.assertEqual([row['input']['override_id'] for row in result['observations']], [0, 1, 2, 2, 1, 0])
            self.assertEqual([row['revision'] for row in result['observations']],
                             [result['initial_revision']] + [result['active_revision']] * 5)

            recording = SessionRecording(first / 'run')
            self.assertEqual(recording.session.status, 'COMPLETE')
            self.assertIn(result['active_revision'], {item[-2] for item in recording.dataset_revisions()})
            from core.diagnostics.events import RECORD
            bus_state = [RECORD.unpack(payload) for _, name, payload in recording.event_records()
                         if name == 'System.Event.RecordV1' and RECORD.unpack(payload)[2] == 6]
            self.assertEqual([(record[7], record[-3:-1]) for record in bus_state],
                             [(60_000_000, (1, 3)), (70_000_000, (3, 1))])
            outputs, rx_bits, direction, payloads, counts, buses, fd = [], [], [], [], [], [], []
            for entry in recording.session.manifest['segments']:
                mdf = Mdf(str(recording.session.segment(entry)), convert_after_read=False)
                if 'Signal.Value1' in mdf:
                    outputs.extend(mdf.get_channel_data('Signal.Value1'))
                    rx_bits.extend(map(int, mdf.get_channel_data('Signal.Value1.OriginalInputBits')))
                if 'System.Can.1.Tx' in mdf:
                    counts.extend(map(int, mdf.get_channel_data('System.Can.1.Tx')))
                if 'CAN_DataFrame.Dir' in mdf:
                    direction.extend(map(int, mdf.get_channel_data('CAN_DataFrame.Dir')))
                    buses.extend(map(int, mdf.get_channel_data('CAN_DataFrame.BusChannel')))
                    fd.extend(map(int, mdf.get_channel_data('CAN_DataFrame.EDL')))
                    payloads.extend(bytes(item)[:8] for item in mdf.get_channel_data('CAN_DataFrame.DataBytes'))
            self.assertEqual(outputs, values)
            self.assertEqual(counts, [0, 6])
            self.assertEqual(recording.session.manifest['context']['virtual_can_seed'], 42)
            self.assertEqual(rx_bits, [int.from_bytes(pack('<d', value), 'little') for value in [2, 4, 4, 4, 4, 4]])
            self.assertEqual(direction, [0, 1] * 6)
            self.assertEqual(buses[::2], [0, 0, 1, 0, 1, 0])
            self.assertEqual(fd, [0, 1] * 6)
            self.assertEqual(payloads[0], bytes.fromhex('0204000000000000'))
            self.assertEqual(payloads[-1], pack('<q', 52))  # 13 physical units, quarter-unit TX scale.

    def test_session_conflict_authorization_and_boot_reset(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            allow = lambda who, action, _: who != 'reader' or action == 'read'
            with open_host(BUILD, root / 'journal', UUID(int=1).hex, 'owner',
                           authorize=allow, stimulation=True) as host:
                second = EngineeringSession('second', calibration=host.service, authorize=allow)
                denied = EngineeringSession('reader', calibration=host.service, authorize=allow)
                args = {'object': INPUT, 'priority': 10, 'ttl_ns': 20, 'points': [[0, 2.0]]}
                host.call('stim-start', args, now=0)
                with self.assertRaises(PermissionError):
                    host.call('stim-start', args, now=1, engineering=denied)
                with self.assertRaisesRegex(ValueError, 'Equal-priority'):
                    host.call('stim-start', args, now=1, engineering=second)
                host.cancel_stimulation(host.engineering)
                host.call('stim-start', args, now=2, engineering=second)
                self.assertEqual(host.call('stim-status', {'object': INPUT}, now=21)['source_id'], 2)
                self.assertIsNone(host.call('stim-status', {'object': INPUT}, now=22)['source_id'])
                host.call('stim-start', args, now=23)
            with open_host(BUILD, root / 'journal', UUID(int=2).hex, 'owner',
                           authorize=allow, stimulation=True) as rebooted:
                self.assertIsNone(rebooted.call('stim-status', {'object': INPUT}, now=0)['source_id'])
