from dataclasses import replace
import unittest

from engineering.findsys.registry import Discovery, manual_endpoint, virtual_device
from simulation.virtual_ecu.model import VirtualECU


class FindSysTest(unittest.TestCase):
    def test_virtual_discovery_and_connection_admission(self):
        ecu = VirtualECU(19)
        ecu.boot()
        profile = dict(firmware="SIL-1", generation=3, catalog_hash="a" * 64,
                       capabilities={"measurement"}, endpoint=("127.0.0.1", 7500))
        device = virtual_device(ecu, 1, **profile)
        registry = Discovery(lease_ns=10)
        registry.discover([device, device], 0)
        self.assertEqual(registry.identify(device.identity, 0), device)
        with self.assertRaisesRegex(ValueError, "incompatible"):
            registry.connect(device.identity, device, 0, compatible=lambda _: False, open_session=None)
        opened = registry.connect(device.identity, device, 0, compatible=lambda _: True,
                                  open_session=lambda *args: args)
        self.assertEqual(opened, (device.endpoint, device.identity, device.incarnation))
        with self.assertRaisesRegex(LookupError, "stale"):
            registry.identify(device.identity, 10)
        ecu.schedule_fault(11, 1, "reboot")
        ecu.run_until(11)
        restarted = virtual_device(ecu, 1, **profile)
        registry.discover([restarted], 11)
        self.assertEqual(restarted.identity, device.identity)
        self.assertNotEqual(restarted.boot, device.boot)
        with self.assertRaisesRegex(ValueError, "device changed"):
            registry.connect(device.identity, device, 11, compatible=lambda _: True, open_session=None)
        registry.discover([replace(restarted, endpoint=("127.0.0.2", 7500))], 12)
        with self.assertRaisesRegex(ValueError, "duplicate"):
            registry.identify(device.identity, 12)

    def test_manual_unicast(self):
        self.assertEqual(manual_endpoint("::1", 7500), ("::1", 7500))
        with self.assertRaises(ValueError):
            manual_endpoint("224.0.0.1", 7500)
