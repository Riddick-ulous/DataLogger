"""Actual native RT-owner interruption with ICD-04 recovery and MDF readback."""
from contextlib import ExitStack
from hashlib import sha256
import json
from os import environ
from pathlib import Path
from signal import SIGKILL
from tempfile import TemporaryDirectory
import unittest

from mdfreader import Mdf

from core.can.dbc_tx import compile_tx
from core.wire.recovery import RecoveringReceiver
from services.mdf.segment_writer import SegmentWriter, Window
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.peer_recovery import RecoveryLink, VirtualWirePeer
from simulation.virtual_ecu.reference_native import open_native_node

BUILD = Path(environ.get('VCLP_REFERENCE_BUILD', 'build/host'))
MS = 1_000_000


@unittest.skipUnless((BUILD / 'vclp_reference_vehicle').is_file(), 'four-app host build required')
class IndependentReferenceOwners(unittest.TestCase):
    def test_rt_b_restarts_at_nonzero_time_without_resetting_rt_a(self):
        plans = json.loads((BUILD / 'reference.profile.json').read_text())['apps']
        ecu = VirtualECU(33)
        ecu.boot()
        with ExitStack() as owners:
            def activate(node, time=0):
                owner = owners.enter_context(open_native_node(BUILD, plans, node, ecu.nodes[node].boot_id, time))
                owner.expect('deploy-prepare 0 0 0 0', 'prepared')
                owner.expect('deploy-activate', 'activated')
                return owner

            a, b = activate(1), activate(2)
            a_start, _ = a.step(1, 0)
            b_start, _ = b.step(2, 0)
            a_pid, b_pid = a.process.pid, b.process.pid
            b.process.kill()
            self.assertEqual(b.process.wait(timeout=5), -SIGKILL)
            ecu.schedule_fault(1, 2, 'stop')
            ecu.run_until(5 * MS)
            a_during, _ = a.step(1, 5 * MS)
            # Present an off-phase restart time and verify the first local
            # RT-B release aligns to its existing 100 ms scheduler phase.
            ecu.schedule_fault(51 * MS, 2, 'reboot')
            ecu.run_until(51 * MS)
            b = activate(2, 51 * MS)
            self.assertNotEqual(b.process.pid, b_pid)
            self.assertEqual(a.process.pid, a_pid)
            b_restored, _ = b.step(2, 100 * MS)
            self.assertEqual((b_restored.commit, b_restored.dispatch_ns, b_restored.boot.hex()),
                             (1, 100 * MS, ecu.nodes[2].boot_id))
            self.assertNotEqual(b_start.boot, b_restored.boot)
            self.assertEqual((a_during.boot, a_during.commit), (a_start.boot, a_start.commit + 1))

    def test_native_rt_restart_keeps_peer_owner_executing(self):
        design = json.loads((BUILD / 'reference.profile.json').read_text())
        plans = design['apps']
        ecu = VirtualECU(32)
        ecu.boot()
        old_boot, peer_boot = (ecu.nodes[node].boot_id for node in (1, 2))
        slot = plans[0]['output_slot']
        source_types = {slot: 10}
        catalog = sha256((BUILD / "reference.catalog.json").read_bytes()).hexdigest()
        wire = VirtualWirePeer(1, 2, 1, 1, catalog, 'split-reference',
                               source_types, ((slot, 0, 10, 0, 0),))
        receiver = RecoveringReceiver(2, 3, 1, 1, catalog, 'split-reference', source_types)
        ecu.attach_recovery_link(RecoveryLink(ecu, wire, receiver))
        sensitivity = (12., 20., 290., 350.)
        sensors = [compile_tx(Path(f'projects/reference_vehicle/bus{i}.dbc').read_text(),
                              plan['owner'] + 'Plant') for i, plan in enumerate(plans)]
        rows = [[], [], [], []]

        with ExitStack() as owners:
            def start(node, time):
                native = owners.enter_context(open_native_node(BUILD, plans, node, ecu.nodes[node].boot_id, time))
                native.expect('deploy-prepare 0 0 0 0', 'prepared')
                native.expect('deploy-activate', 'activated')
                self.assertEqual(native.deployment_status(), (1, tuple(plan['task'] for plan in native.plans)))
                return native

            a, b = start(1, 0), start(2, 0)
            first_pid, peer_pid = a.process.pid, b.process.pid
            first_incarnation, peer_incarnation = a.deployment_incarnation(), b.deployment_incarnation()
            mirrored, current, local_epoch = None, None, 0
            for stamp in range(0, 301 * MS, 5 * MS):
                if stamp == 100 * MS:
                    a.process.kill()
                    self.assertEqual(a.process.wait(timeout=5), -SIGKILL)
                    ecu.schedule_fault(stamp, 1, 'stop')
                    wire.records = ((slot, 0, 10, 0, 0),)
                    wire.sequence = 0xffffffff
                if stamp == 200 * MS:
                    ecu.schedule_fault(stamp, 1, 'reboot')
                ecu.run_until(stamp)
                if stamp == 200 * MS:
                    a = start(1, stamp)
                if mirrored is not receiver.receiver or local_epoch == 0:
                    mirrored = receiver.receiver
                    local_epoch += 1
                    current = None
                    b.expect(f'peer-bind 3 1 {local_epoch} {stamp}', 'mirrored')
                if receiver.current is not None and receiver.current is not current:
                    header, records = receiver.current
                    _, quality, _, offset, bits = records[0]
                    if current is None:
                        quality |= 16
                    b.expect(f'peer 3 {header.sequence} {local_epoch} {header.base_time_ns + offset} '
                             f'{quality} {bits} 1', 'mirrored')
                    current = receiver.current

                for core, plan in enumerate(plans):
                    if stamp % plan['period_ns'] or (core < 2 and not ecu.nodes[1].running):
                        continue
                    native = a if core < 2 else b
                    sensor = sensors[core]
                    frame = sensor.encode({sensor.fields[0].name: sensitivity[core]})
                    native.expect(f'rx {core} {stamp // MS + 1} {stamp} {stamp} 1 {frame.payload.hex()}', 'rx 0')
                    row, _ = native.step(core, stamp)
                    rows[core].append(row)
                    if core == 0:
                        wire.publish(ecu, ((slot, row.quality, row.type, 0, row.bits),),
                                     delay_ns=130 * MS if stamp == 90 * MS else 1)

            self.assertNotEqual(a.process.pid, first_pid)
            self.assertNotEqual(a.deployment_incarnation(), first_incarnation)
            self.assertEqual((b.process.pid, b.deployment_incarnation()), (peer_pid, peer_incarnation))
            self.assertIsNone(b.process.poll())
            self.assertEqual({row.boot.hex() for row in rows[0]}, {old_boot, ecu.nodes[1].boot_id})
            self.assertEqual({row.boot.hex() for row in rows[3]}, {peer_boot})
            self.assertEqual([row.commit for row in rows[3]], list(range(1, 8)))
            self.assertEqual([row.quality & 1 for row in rows[3]], [0, 1, 0, 0, 0, 1, 1])
            outcomes = [event['outcome'] for event in ecu.trace if event['kind'] == 'packet']
            self.assertIn('stale_boot', outcomes)
            self.assertEqual(outcomes.count('peer_hello'), 2)
            self.assertEqual(outcomes.count('peer_synchronized'), 2)

            with TemporaryDirectory() as temporary:
                root = Path(temporary) / 'recording'
                writer = SegmentWriter(root, {plans[0]['output_slot']: 'Dynamics', plans[3]['output_slot']: 'Energy'})
                try:
                    observations = sorted(rows[0] + rows[3], key=lambda row: row.dispatch_ns)
                    for begin, end in ((0, 199 * MS), (200 * MS, 300 * MS)):
                        window = tuple(row for row in observations if begin <= row.dispatch_ns <= end)
                        self.assertTrue(writer.submit(Window(window, end_ns=end)))
                finally:
                    report = writer.close()
                self.assertEqual(report['status'], 'COMPLETE', report)
                quality, commits, boots = [], [], set()
                for path in sorted(root.glob('segment_*.mf4')):
                    recording = Mdf(str(path), convert_after_read=False)
                    quality.extend(map(int, recording.get_channel_data('Energy.Quality')))
                    commits.extend(recording.get_channel_data('Energy.Commit'))
                    boots.update(f'{int(hi):016x}{int(lo):016x}' for hi, lo in
                                 zip(recording.get_channel_data('Dynamics.Boot0'),
                                     recording.get_channel_data('Dynamics.Boot8')))
                self.assertEqual([value & 1 for value in quality], [0, 1, 0, 0, 0, 1, 1])
                self.assertEqual(commits, list(range(1, 8)))
                self.assertEqual(boots, {old_boot, ecu.nodes[1].boot_id})
            evidence = environ.get('VCLP_SPLIT_OWNER_EVIDENCE')
            if evidence:
                Path(evidence).write_text(json.dumps({
                    'initial_rt_a': {'pid': first_pid, 'boot': old_boot, 'exit': -SIGKILL},
                    'restarted_rt_a': {'pid': a.process.pid, 'boot': ecu.nodes[1].boot_id},
                    'rt_b': {'pid': peer_pid, 'boot': peer_boot, 'energy_commits': list(range(1, 8)),
                             'energy_valid': [value & 1 for value in quality]},
                    'packet_outcomes': {name: outcomes.count(name) for name in sorted(set(outcomes))},
                }, indent=2) + '\n')
