from dataclasses import replace
from pathlib import Path
from struct import pack, unpack
import subprocess
import tempfile
import unittest
from uuid import UUID

import mdfreader

from core.time.coordination import HostTimeCoordinator
from core.time.mapping import AffineMapping, ClockMapping
from core.time.status import TimeStatus
from core.wire.recovery import RecoveringReceiver
from engineering.common.system_status import view as system_view
from services.mdf.committed import Observation
from services.measurement.acquisition import AcquisitionManager
from services.mdf.segment_writer import SegmentWriter, Window
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.native_peer import NativePeerInput
from simulation.virtual_ecu.peer_measurement import PeerMeasurements
from simulation.virtual_ecu.peer_recovery import RecoveryLink, VirtualWirePeer

FIXTURE = Path(__file__).resolve().parents[2] / "build/host/vclp_virtual_runtime"


@unittest.skipUnless(FIXTURE.is_file(), "build the native host fixture first")
class NativePeer(unittest.TestCase):
    def test_clock_discontinuity_resnapshots_native_input_and_records_both_epochs(self):
        ecu = VirtualECU(73)
        ecu.boot()
        group = ((0, 1, 10, 0, int.from_bytes(pack("<d", 2), "little")),)
        slots = {0: 10}
        peer = VirtualWirePeer(1, 2, 1, 3, "catalog", "deployment", slots, group)
        receiver = RecoveringReceiver(2, 3, 1, 3, "catalog", "deployment", slots)
        ecu.attach_recovery_link(RecoveryLink(ecu, peer, receiver))
        bridge = NativePeerInput(receiver, peer)
        boot = ecu.nodes[1].boot_id
        rows = []
        locked = TimeStatus(UUID(int=1), 1, UUID(hex=boot), 1, "LOCKED", 100, 0)
        clock = HostTimeCoordinator(ClockMapping(AffineMapping(locked, 0, 1000, 0)),
                                    drift_bound_ppb=1_000_000)

        with subprocess.Popen([FIXTURE], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
            def command(text):
                process.stdin.write(text + "\n")
                process.stdin.flush()
                return process.stdout.readline().strip()

            def sample(time):
                ecu.run_until(time)
                self.assertEqual(command(bridge.command(ecu)), "peer 0")
                sample_line = command("2")
                if sample_line == "drained":
                    return None
                self.assertTrue(sample_line.startswith("data "))
                row = Observation.from_native_line(sample_line[5:])
                self.assertEqual(process.stdout.readline().strip(), "drained")
                rows.append(row)
                return row

            process.stdin.write(ecu.nodes[2].boot_id + "\n")
            process.stdin.flush()
            self.assertIsNotNone(sample(2))
            ecu.run_until(9)
            peer.publish(ecu, group)
            self.assertEqual(sample(9).source_ns, 9)
            peer.publish(ecu, group, delay_ns=12)
            ecu.schedule_fault(10, 1, "clock_step", offset_ns=-10)
            self.assertIsNone(sample(10))
            self.assertIsNone(receiver.current)
            clock.master_lost(10)
            self.assertEqual(clock.observe(11)[1].quality, "PARTITIONED")
            updated = sample(12)
            self.assertEqual((updated.epoch, updated.source_ns, updated.quality), (2, 1, 17))
            self.assertEqual(ecu.nodes[1].boot_id, boot)
            clock.rejoin(AffineMapping(replace(locked, epoch=updated.epoch, last_sync_ns=12), 12, 1012, 0))
            mapped, status = clock.observe(21)
            self.assertEqual((mapped, status.epoch, status.quality), (1021, 2, "LOCKED"))
            held = sample(21)
            self.assertEqual((held.epoch, held.source_ns, held.source_seq),
                             (updated.epoch, updated.source_ns, updated.source_seq))
            self.assertTrue(any(event.get("outcome") == "peer_rejected" for event in ecu.trace))
            process.stdin.write("3\n")
            process.stdin.close()
            self.assertEqual(process.wait(timeout=5), 0)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "recording"
            writer = SegmentWriter(root, {1: "Derived"})
            try:
                self.assertTrue(writer.submit(Window(tuple(rows), end_ns=21)))
            finally:
                report = writer.close()
            self.assertEqual(report["status"], "COMPLETE")
            recording = mdfreader.Mdf(str(root / "segment_000000.mf4"))
            self.assertEqual(recording.get_channel_data("Derived.SourceNs").tolist(), [1, 9, 1, 1])
            self.assertEqual(recording.get_channel_data("Derived.Epoch").tolist(), [1, 1, 2, 2])
            self.assertEqual(recording.get_channel_data("Derived.DispatchNs").tolist(), [2, 9, 12, 21])

    def test_native_task_and_recording_follow_resnapshot(self):
        for group in (False, True):
            with self.subTest(group=group):
                self.exercise(group)

    def exercise(self, group):
        def record(value):
            first = (0, 1, 10, 0, int.from_bytes(pack("<d", value), "little"))
            second = (1029, 1, 10, 1, int.from_bytes(pack("<d", 3 * value), "little"))
            return (second, first) if group else (first,)

        slots = {0: 10, 1029: 10} if group else {0: 10}

        ecu = VirtualECU(42)
        ecu.boot()
        peer = VirtualWirePeer(1, 2, 1, 3, "catalog", "deployment", slots, record(2.0))
        receiver = RecoveringReceiver(2, 3, 1, 3, "catalog", "deployment", slots)
        link = RecoveryLink(ecu, peer, receiver)
        ecu.attach_recovery_link(link)
        bridge = NativePeerInput(receiver, peer)
        incarnation = (ecu.nodes[2].boot_id, 3)
        source = ("peer-group", 0)
        acquisition = AcquisitionManager(incarnation, [source], lambda *_: True)
        view = PeerMeasurements(acquisition, source, incarnation)
        display = acquisition.open("display", expires_ns=100, now_ns=0)
        engineering = acquisition.open("engineering", expires_ns=100, now_ns=0)
        acquisition.subscribe(display, source, interval_ns=100, depth=1)
        acquisition.subscribe(engineering, source, interval_ns=0, depth=4)
        lines, observed, orthogonal = [], [], {}
        locked = TimeStatus(UUID(int=1), 0, UUID(hex=ecu.nodes[1].boot_id), 1, "LOCKED", 100, 0)
        clock = HostTimeCoordinator(ClockMapping(AffineMapping(locked, 0, 1000, 0)),
                                    drift_bound_ppb=1_000_000)

        def send(command):
            process.stdin.write(command + "\n")
            process.stdin.flush()

        def tick(time):
            ecu.run_until(time)
            command = bridge.command(ecu)
            send(command)
            status = process.stdout.readline().strip()
            self.assertEqual(status, "peer 0")
            lines.append(status)
            view.acknowledge(bridge, command, status, time)
            if time == 4 and not view.current.valid:
                clock.master_lost(time)
            if time == 7 and view.current.valid:
                clock.rejoin(AffineMapping(replace(locked, last_sync_ns=time), time, 1000 + time, 0))
            mapped, time_status = clock.observe(time)
            self.assertEqual(mapped, 1000 + time)
            orthogonal[time] = system_view(time=time_status,
                                           link="SYNCHRONIZED" if bridge.session else "UNAVAILABLE")
            samples, drops = acquisition.drain(engineering, source, now_ns=time)
            self.assertEqual(drops, 0)
            observed.extend(samples)
            if time == 4:
                invalid, = acquisition.drain(display, source, now_ns=time)[0]
                self.assertIsNone(invalid[0])
                self.assertFalse(invalid[1].valid)
                self.assertEqual(invalid[1].values, ())
            send("2")
            line = process.stdout.readline().strip()
            if line.startswith("data "):
                lines.append(line)
                line = process.stdout.readline().strip()
            self.assertEqual(line, "drained")

        process = subprocess.Popen([FIXTURE] + (["--peer-group"] if group else []),
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            send(ecu.nodes[2].boot_id)
            tick(1)
            tick(2)
            peer.publish(ecu, record(4.0))
            tick(3)
            ecu.schedule_fault(4, 1, "link_down", 2)
            tick(4)
            peer.publish(ecu, record(7.0))
            ecu.schedule_fault(5, 1, "link_up", 2)
            tick(7)
            peer.publish(ecu, record(99.0), delay_ns=6)
            peer.records = record(9.0)
            ecu.schedule_fault(8, 1, "reboot")
            tick(8)
            tick(13)
            peer.publish(ecu, record(99.0), delay_ns=6)
            peer.generation = 4
            peer.deployment_hash = "replacement"
            peer.records = record(10.0)
            replacement = RecoveringReceiver(2, 3, 1, 4, "catalog", "replacement", slots)
            link.readmit(replacement)
            bridge.readmit(replacement)
            tick(14)
            tick(17)
            admitted = replacement.current
            ecu.run_until(20)
            self.assertIs(replacement.current, admitted)
            send("3")
            process.stdin.close()
            self.assertEqual(process.wait(timeout=5), 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            process.stdin.close()
            process.stdout.close()
        self.assertEqual(orthogonal[4]["health"]["time"]["quality"], "PARTITIONED")
        self.assertEqual(orthogonal[4]["health"]["link"], "UNAVAILABLE")
        self.assertEqual(orthogonal[7]["health"]["time"]["quality"], "LOCKED")
        self.assertEqual(orthogonal[7]["health"]["link"], "SYNCHRONIZED")
        self.assertIsNone(orthogonal[7]["health"]["power"])
        self.assertEqual([item.valid for _, item in observed], [False, True, True, False, True, False, True, False, True])
        valid = [(ns, item) for ns, item in observed if item.valid]
        self.assertEqual([ns for ns, _ in valid], [1, 2, 6, 9, 14])
        self.assertEqual([item.mirror_commit for _, item in valid], [1, 2, 3, 4, 5])
        self.assertEqual([item.sequence for _, item in valid], [0xffffffff, 0, 1, 2, 3])
        self.assertEqual([item.generation for _, item in valid], [3, 3, 3, 3, 4])
        self.assertNotEqual(valid[0][1].boot, valid[-1][1].boot)
        self.assertTrue(all(len(item.values) == len(slots) and item.node == 2 for _, item in valid))
        self.assertEqual([line for line in lines if line.startswith("peer ")],
                         ["peer 0"] * 9)
        rows = tuple(Observation.from_native_line(line[5:]) for line in lines if line.startswith("data "))
        self.assertEqual([row.dispatch_ns for row in rows], [2, 3, 7, 13, 17])
        self.assertEqual([row.source_seq for row in rows], [0xffffffff, 0, 1, 2, 3])
        expected = [8., 16., 28., 36., 40.] if group else [5., 9., 15., 19., 21.]
        self.assertEqual([unpack("<d", row.bits.to_bytes(8, "little"))[0] for row in rows],
                         expected)
        self.assertEqual([row.generation for row in rows], [3] * 5)
        self.assertEqual([(row.source_ns, row.commit) for row in rows], [(1, 1), (2, 2), (6, 3), (9, 4), (14, 5)])
        self.assertEqual([row.quality for row in rows], [17, 1, 17, 17, 17])
        self.assertTrue(any(event.get("outcome") == "stale_boot" for event in ecu.trace))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "recording"
            writer = SegmentWriter(root, {1: "Derived"})
            try:
                self.assertTrue(writer.submit(Window(rows)))
            finally:
                report = writer.close()
            self.assertEqual(report["status"], "COMPLETE")
            recording = mdfreader.Mdf(str(root / "segment_000000.mf4"))
            self.assertEqual(recording.get_channel_data("Derived").tolist(), expected)
