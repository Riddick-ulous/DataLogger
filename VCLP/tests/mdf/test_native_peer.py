from pathlib import Path
from struct import pack, unpack
import subprocess
import tempfile
import unittest

import mdfreader

from core.wire.recovery import RecoveringReceiver
from services.mdf.committed import Observation
from services.mdf.segment_writer import SegmentWriter, Window
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.native_peer import NativePeerInput
from simulation.virtual_ecu.peer_recovery import RecoveryLink, VirtualWirePeer

FIXTURE = Path(__file__).resolve().parents[2] / "build/host/vclp_virtual_runtime"


@unittest.skipUnless(FIXTURE.is_file(), "build the native host fixture first")
class NativePeer(unittest.TestCase):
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
        ecu.attach_recovery_link(RecoveryLink(ecu, peer, receiver))
        bridge = NativePeerInput(receiver, peer)
        commands = [ecu.nodes[2].boot_id]

        def tick(time):
            ecu.run_until(time)
            commands.extend((bridge.command(ecu), "2"))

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
        commands.append("3")
        process = subprocess.run([FIXTURE] + (["--peer-group"] if group else []), input="\n".join(commands) + "\n",
                                encoding="utf-8", capture_output=True, timeout=5)
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
        lines = process.stdout.splitlines()
        self.assertEqual([line for line in lines if line.startswith("peer ")],
                         ["peer 0"] * 7)
        rows = tuple(Observation.from_native_line(line[5:]) for line in lines if line.startswith("data "))
        self.assertEqual([row.dispatch_ns for row in rows], [2, 3, 7, 13])
        self.assertEqual([row.source_seq for row in rows], [0xffffffff, 0, 1, 2])
        expected = [8., 16., 28., 36.] if group else [5., 9., 15., 19.]
        self.assertEqual([unpack("<d", row.bits.to_bytes(8, "little"))[0] for row in rows],
                         expected)
        self.assertEqual([row.generation for row in rows], [3] * 4)
        self.assertEqual([(row.source_ns, row.commit) for row in rows], [(1, 1), (2, 2), (6, 3), (9, 4)])
        self.assertEqual([row.quality for row in rows], [17, 1, 17, 17])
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
