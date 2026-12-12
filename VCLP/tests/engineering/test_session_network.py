from contextlib import ExitStack, closing
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from time import sleep
import unittest

from engineering.network.client import Client, RemoteError
from engineering.sysinspect.download import download
from engineering.sysinspect.relay import Receiver, Relay
from engineering.sysinspect.session_recording import SessionRecording
import test_network

KEYS = test_network.KEYS


@unittest.skipUnless((Path('build/host') / 'vclp_virtual_runtime').is_file(), 'native host required')
class SessionNetworkTest(unittest.TestCase):
    def test_one_stream_multicast_and_resume_while_recording(self):
        with TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder)
            host = test_network.NetworkEngineering()
            stack.callback(host.doCleanups)
            _, device = host.start(root)
            control = stack.enter_context(Client(device['endpoint']))
            control.hello(device, KEYS['operator'])
            control.call('record-start', name='historical')
            sleep(.12)
            control.call('record-stop')
            history, = control.call('session-list')
            self.assertEqual(history['status'], 'COMPLETE')
            files = control.call('session-files', name=history['name'], identity=history['identity'])
            with self.assertRaises(RemoteError):
                control.call('session-read', name=history['name'], identity=history['identity'],
                             artifact='../keys.json', sha256=None, offset=0)
            segment = next(item for item in files if item['name'].endswith('.mf4'))
            target = root / 'download'
            target.mkdir()
            partial = target / f".{segment['name']}.{segment['sha256']}.partial"
            partial.write_bytes((root / 'recordings' / 'historical' / segment['name']).read_bytes()[:33])
            control.call('record-start', name='active')
            objects = [row['object_id'] for row in control.call('catalog') if row['name'] == 'Signal.Value1']
            with closing(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) as probe:
                probe.bind(('127.0.0.1', 0))
                port = probe.getsockname()[1]
            settings = dict(group='239.42.10.13', port=port, interface='127.0.0.1')
            relay = stack.enter_context(closing(Relay(device, KEYS['reader'], objects, **settings)))
            with self.assertRaises(RemoteError):
                Relay(device, KEYS['reader'], objects, **settings)
            first_packets = []
            for count in (1, 2, 16):
                with ExitStack() as listeners:
                    receivers = [listeners.enter_context(closing(Receiver(relay.descriptor, **settings)))
                                 for _ in range(count)]
                    sleep(.075)
                    before = relay.samples_sent
                    relay.pump()
                    sent = relay.samples_sent - before
                    self.assertGreater(sent, 0)
                    batch = [[receiver.receive() for _ in range(sent)] for receiver in receivers]
                    self.assertTrue(all(rows == batch[0] for rows in batch))
                    first_packets.extend(batch[0])
            self.assertTrue(all(identity == objects[0] and row['quality'] & 1 for identity, row in first_packets))
            with closing(Receiver(relay.descriptor, **settings)) as receiver:
                relay.send(objects[0], first_packets[0][1], 0)
                receiver.receive()
                relay.sequence += 1
                relay.send(objects[0], first_packets[0][1], 2)
                receiver.receive()
                self.assertEqual((receiver.gaps, receiver.source_loss), (1, 2))
            download(control, history, target)
            self.assertFalse(partial.exists())
            self.assertEqual(str(SessionRecording(target).session.identity), history['identity'])
            self.assertEqual(control.call('record-status')['status'], 'OPEN')
            relay.close()
            sleep(.05)
            with closing(Relay(device, KEYS['reader'], objects, **settings)) as replacement:
                self.assertNotEqual(relay.descriptor['stream'], replacement.descriptor['stream'])
            control.call('record-stop')

    def test_expired_profile_can_be_readmitted_and_hello_rejects_old_generation(self):
        from services.measurement.acquisition import AcquisitionManager
        from services.telemetry.profiles import Profiles
        owner = AcquisitionManager(('boot', 3), ['slot'], lambda *_: True)
        profiles = Profiles(owner, {'signal': 'slot'})
        first = owner.open('reader', expires_ns=10, now_ns=0)
        old = profiles.attach(first, ['signal'], 12)
        owner.expire(10)
        second = owner.open('reader', expires_ns=20, now_ns=10)
        new = profiles.attach(second, ['signal'], 12)
        self.assertNotEqual(old['stream'], new['stream'])
        with TemporaryDirectory() as folder, ExitStack() as stack:
            host = test_network.NetworkEngineering()
            stack.callback(host.doCleanups)
            _, device = host.start(Path(folder))
            with Client(device['endpoint']) as client:
                with self.assertRaises(RemoteError) as error:
                    client.hello(device | {'generation': device['generation'] - 1}, KEYS['reader'])
                self.assertEqual(error.exception.code, 'STALE_SESSION')
