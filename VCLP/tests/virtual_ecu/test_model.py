import json
import unittest

from contracts.wire.format import Header
from core.wire.codec import Session, encode
from simulation.transports.network import NetworkProfile
from simulation.virtual_ecu import VirtualECU


class VirtualECUFoundation(unittest.TestCase):
    def test_source_clock_discontinuity_is_explicit_and_replayable(self):
        def replay():
            ecu = VirtualECU(41)
            ecu.boot()
            ecu.schedule_fault(100, 1, "clock_step", offset_ns=-40)
            ecu.schedule_task(100, 1, 0, 3)
            ecu.run_until(100)
            self.assertEqual(ecu.now_ns, 100)
            self.assertEqual(ecu.source_time_ns(1), 60)
            self.assertEqual(ecu.source_time_ns(2), 100)
            ecu.schedule_fault(120, 1, "reboot")
            ecu.run_until(120)
            self.assertEqual(ecu.source_time_ns(1), 120)
            return ecu.trace
        first = replay()
        self.assertEqual(first, replay())
        self.assertEqual(first[3]["kind"], "clock_step")
        self.assertEqual((first[3]["previous_source_ns"], first[3]["source_ns"]),
                         (100, 60))
        with self.assertRaises(ValueError):
            VirtualECU(1).schedule_fault(10, 1, "clock_step", offset_ns=-11)

    def test_sil_001_three_nodes_and_four_reserved_user_cores(self):
        ecu = VirtualECU(42)
        ecu.boot()
        self.assertEqual(len(ecu.nodes), 3)
        self.assertEqual(len({node.boot_id for node in ecu.nodes.values()}), 3)
        self.assertTrue(all(node.running for node in ecu.nodes.values()))
        self.assertEqual([event["user_cores"] for event in ecu.trace], [(), (0, 1), (2, 3)])
        with self.assertRaises(ValueError):
            ecu.schedule_task(1, 0, 4, 1)
        with self.assertRaises(ValueError):
            ecu.schedule_task(1, 1, 2, 1)

    def test_sil_002_virtual_time_tie_break_and_seed_replay(self):
        def scenario(seed):
            ecu = VirtualECU(seed)
            ecu.boot()
            for node, core, task in ((2, 3, 5), (1, 1, 9), (1, 0, 10), (2, 2, 2)):
                ecu.schedule_task(100, node, core, task)
            ecu.run_until(100)
            return ecu
        first, replay = scenario(42), scenario(42)
        self.assertEqual(json.dumps(first.trace), json.dumps(replay.trace))
        self.assertEqual([(e["node"], e["core"], e["task"]) for e in first.trace[3:]],
                         [(1, 0, 10), (1, 1, 9), (2, 2, 2), (2, 3, 5)])
        self.assertEqual(first.synthetic_value(1, 7, 9), first.synthetic_value(1, 7, 9))
        self.assertNotEqual(first.synthetic_value(1, 7, 9), scenario(43).synthetic_value(1, 7, 9))
        with self.assertRaises(ValueError):
            first.run_until(99)

    def test_sil_003_link_loss_and_reboot_do_not_stop_healthy_node(self):
        ecu = VirtualECU(5)
        ecu.boot()
        original_boot = ecu.nodes[0].boot_id
        ecu.send(0, 1, b"one", 10)
        ecu.schedule_fault(5, 0, "link_down", 1)
        ecu.schedule_fault(12, 0, "link_up", 1)
        ecu.send(0, 2, b"old boot", 20)
        ecu.schedule_fault(15, 0, "reboot")
        ecu.schedule_task(20, 2, 3, 1)
        ecu.run_until(20)
        self.assertEqual([e["outcome"] for e in ecu.trace if e["kind"] == "packet"],
                         ["gap", "stale_boot"])
        self.assertNotEqual(ecu.nodes[0].boot_id, original_boot)
        self.assertTrue(ecu.nodes[2].running)
        self.assertEqual(ecu.trace[-1]["kind"], "task")

    def test_duplicate_and_delayed_transport_trace_is_replayable(self):
        def replay():
            ecu = VirtualECU(99)
            ecu.boot()
            ecu.send(1, 2, b"frame", 30)
            ecu.send(1, 2, b"frame", 30)
            ecu.run_until(29)
            self.assertEqual(len([e for e in ecu.trace if e["kind"] == "packet"]), 0)
            ecu.run_until(30)
            return ecu.trace
        first = replay()
        self.assertEqual(first, replay())
        self.assertEqual([e["outcome"] for e in first if e["kind"] == "packet"],
                         ["delivered", "delivered"])

    def test_injected_duplicates_share_the_link_queue_bound(self):
        def replay():
            ecu = VirtualECU(99)
            ecu.boot()
            ecu.configure_network(1, 2, NetworkProfile(depth=3, duplicate_ppm=1_000_000))
            ecu.send(1, 2, b"one", 4)
            ecu.send(1, 2, b"two", 4)
            ecu.send(1, 2, b"three", 4)
            ecu.run_until(4)
            return ecu.trace[3:]
        result = replay()
        self.assertEqual(result, replay())
        self.assertEqual([event['reason'] for event in result if event['kind'] == 'network_drop'],
                         ['duplicate_overflow', 'overflow'])
        self.assertEqual([bytes.fromhex(event['payload_hex']) for event in result if event['kind'] == 'packet'],
                         [b'one', b'one', b'two'])

    def test_node_stop_does_not_stop_peer_or_sil_clock(self):
        ecu = VirtualECU(11)
        ecu.boot()
        ecu.send(0, 1, b"late", 10)
        ecu.schedule_fault(5, 1, "stop")
        ecu.schedule_task(10, 1, 0, 1)
        ecu.schedule_task(10, 2, 2, 1)
        ecu.run_until(10)
        self.assertEqual([event["outcome"] for event in ecu.trace if event["kind"] == "packet"],
                         ["gap"])
        self.assertEqual([event["kind"] for event in ecu.trace[-3:]],
                         ["packet", "task_skipped", "task"])
        self.assertEqual(ecu.now_ns, 10)

    def test_existing_wire_receiver_handles_gap_duplicate_and_crc(self):
        ecu = VirtualECU(17)
        ecu.boot()
        session = Session(1, 2, 3, 4, 5, 7)
        slot_types = {65535: 9}
        ecu.install_wire_session(0, 1, session, 0, slot_types)
        def packet(sequence):
            header = Header(1, 0, 1, 2, 3, 4, 5, sequence, 7, 0, 1)
            return encode(header, [(65535, 1, 2, 0x3f800000)], slot_types)
        first = packet(1)
        ecu.send(0, 1, first, 10)
        ecu.send(0, 1, first, 10)
        ecu.send(0, 1, packet(3), 10)
        broken = bytearray(packet(4))
        broken[-1] ^= 1
        ecu.send(0, 1, bytes(broken), 10)
        ecu.run_until(10)
        packets = [event for event in ecu.trace if event["kind"] == "packet"]
        self.assertEqual([event["outcome"] for event in packets],
                         ["wire_delivered", "wire_reject", "wire_delivered", "wire_reject"])
        self.assertEqual([event["wire_gap"] for event in packets], [0, None, 1, None])
        self.assertEqual(packets[0]["wire_records"], ((65535, 1, 2, 0x3f800000),))

    def test_wire_session_requires_reinstallation_after_reboot(self):
        ecu = VirtualECU(23)
        ecu.boot()
        session = Session(1, 2, 3, 4, 5, 7)
        types = {65535: 9}
        ecu.install_wire_session(0, 1, session, 0, types)
        ecu.schedule_fault(5, 0, "reboot")
        ecu.run_until(5)
        packet = encode(Header(1, 0, 1, 2, 3, 4, 5, 1, 7, 0, 1),
                        [(65535, 1, 2, 0x3f800000)], types)
        ecu.send(0, 1, packet, 1)
        ecu.run_until(6)
        self.assertEqual(ecu.trace[-1]["outcome"], "wire_blocked")
        ecu.install_wire_session(0, 1, session, 0, types)
        ecu.send(0, 1, packet, 1)
        ecu.run_until(7)
        self.assertEqual(ecu.trace[-1]["outcome"], "wire_delivered")
