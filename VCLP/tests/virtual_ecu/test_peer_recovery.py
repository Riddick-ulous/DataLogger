import unittest

from core.wire.recovery import RecoveringReceiver
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.peer_recovery import RecoveryLink, VirtualWirePeer


class RemoteRecovery(unittest.TestCase):
    def setUp(self):
        self.ecu = VirtualECU(42)
        self.ecu.boot()
        self.group = ((4, 1, 5, 0, 10), (6, 1, 5, 0, 20))
        types = {4: 5, 6: 5}
        self.sender = VirtualWirePeer(1, 2, 1, 9, "catalog", "deployment", types, self.group)
        self.receiver = RecoveringReceiver(2, 3, 1, 9, "catalog", "deployment", types)
        self.ecu.attach_recovery_link(RecoveryLink(self.ecu, self.sender, self.receiver))

    def test_disconnect_rejoin_wrap_gap_and_delayed_obsolete_boot(self):
        self.assertIsNone(self.receiver.current)
        self.ecu.run_until(2)
        self.assertEqual(self.receiver.current[0].sequence, 0xffffffff)
        self.sender.publish(self.ecu, self.group)
        self.ecu.run_until(3)
        self.assertEqual(self.receiver.current[0].sequence, 0)
        self.ecu.schedule_fault(4, 1, "link_down", 2)
        self.ecu.run_until(4)
        self.sender.publish(self.ecu, self.group)
        self.ecu.run_until(5)
        self.assertIsNone(self.receiver.current)
        self.ecu.schedule_fault(6, 1, "link_up", 2)
        self.ecu.run_until(8)
        self.assertEqual(self.receiver.current[0].sequence, 1)
        self.sender.sequence += 1
        self.sender.publish(self.ecu, self.group)
        self.ecu.run_until(9)
        self.assertIsNone(self.receiver.current)
        self.ecu.run_until(12)
        self.assertEqual(self.receiver.current[0].sequence, 3)
        previous = self.receiver.current[0].boot
        self.sender.publish(self.ecu, self.group, delay_ns=6)
        self.ecu.schedule_fault(13, 1, "reboot")
        self.ecu.run_until(19)
        self.assertNotEqual(self.receiver.current[0].boot, previous)
        self.assertTrue(any(event.get("outcome") == "stale_boot" for event in self.ecu.trace))

    def test_complete_live_source_retries_an_incomplete_baseline(self):
        self.sender.records = self.group[:1]
        self.ecu.run_until(3)
        self.assertIsNone(self.receiver.current)
        self.sender.publish(self.ecu, self.group)
        self.ecu.run_until(6)
        self.assertEqual(self.receiver.current[1], self.group)

    def test_incomplete_and_incompatible_recovery_stay_unavailable(self):
        self.sender.records = self.group[:1]
        self.ecu.run_until(3)
        self.assertIsNone(self.receiver.current)
        self.sender.records = self.group
        self.sender.generation = 10
        self.ecu.schedule_fault(4, 1, "reboot")
        self.ecu.run_until(7)
        self.assertIsNone(self.receiver.current)
        self.sender.generation = 9
        self.ecu.schedule_fault(8, 1, "reboot")
        self.ecu.run_until(11)
        self.assertEqual(self.receiver.current[1], self.group)

    def test_in_flight_control_is_rejected_after_same_boot_link_cycle(self):
        # The first response arrives after the new up transition, but before
        # the new HELLO. It must not restore a baseline on its own.
        self.ecu.run_until(1)
        self.ecu.schedule_fault(1, 1, "link_down", 2)
        self.ecu.schedule_fault(1, 1, "link_up", 2)
        self.ecu.run_until(2)
        self.assertIsNone(self.receiver.current)
        self.assertTrue(any(event.get("outcome") == "peer_control_stale" for event in self.ecu.trace))
        self.ecu.run_until(4)
        self.assertIsNotNone(self.receiver.current)

    def test_multiple_streams_and_reverse_direction_recover_independently(self):
        def attach(source, destination, stream, slot):
            types, records = {slot: 10}, ((slot, 1, 10, 0, 3),)
            sender = VirtualWirePeer(source, destination, stream, 9, "catalog", "deployment", types, records)
            receiver = RecoveringReceiver(source + 1, destination + 1, stream, 9, "catalog", "deployment", types)
            self.ecu.attach_recovery_link(RecoveryLink(self.ecu, sender, receiver))
            return sender, receiver

        slow, slow_rx = attach(1, 2, 2, 8)
        reverse, reverse_rx = attach(2, 1, 1, 10)
        self.ecu.run_until(2)
        for receiver in (self.receiver, slow_rx, reverse_rx):
            self.assertIsNotNone(receiver.current)
        self.sender.sequence = 0
        self.sender.publish(self.ecu, self.group)
        slow.publish(self.ecu, slow.records)
        reverse.publish(self.ecu, reverse.records)
        self.ecu.run_until(2)
        self.assertIsNone(self.receiver.current)
        self.assertEqual([receiver.current[0].sequence for receiver in (slow_rx, reverse_rx)], [0, 0])
        self.ecu.run_until(4)
        self.assertEqual(self.receiver.current[0].sequence, 1)
