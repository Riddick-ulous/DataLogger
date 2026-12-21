"""Actual authored cyclic and event TX through four virtual buses and MDF."""
from contextlib import ExitStack
from dataclasses import asdict
import json
from os import environ
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest import TestCase

from mdfreader import Mdf

from core.can.dbc_tx import compile_tx
from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from services.capture.raw import RawFrame
from services.mdf.segment_writer import SegmentWriter, Window
from simulation.transports.virtual_can import BusProfile
from simulation.virtual_ecu.authored_can import AuthoredCan
from simulation.virtual_ecu.authored_nodes import AuthoredPeer, open_authored_node
from simulation.virtual_ecu.model import VirtualECU

MS = 1_000_000
FIXTURE = '''VERSION "1"
BO_ 1025 Standard: 8 ECU
 SG_ Code : 0|8@1+ (1,0) [0|255] "" ECU
BO_ 288 Arbitration: 8 ECU
 SG_ Code : 0|8@1+ (1,0) [0|255] "" ECU
BO_ 2147488308 Extended: 8 ECU
 SG_ Code : 7|8@0- (1,0) [-128|127] "" ECU
BO_ 900 FD12: 12 ECU
 SG_ Code : 88|8@1+ (1,0) [0|255] "" ECU
BO_ 2147488309 FD64: 64 ECU
 SG_ Code : 504|8@1+ (1,0) [0|255] "" ECU
'''
ROUTES = [('Standard', 9, 0, False, False), ('Arbitration', 32, 0, False, False),
          ('Extended', 10, 1, False, False), ('FD12', 11, 2, True, True), ('FD64', 12, 3, True, False)]


def instrument_fixture(fixture):
    (fixture / 'tx.dbc').write_text(FIXTURE)
    path = fixture / 'project.json'
    cfg = json.loads(path.read_bytes())
    cfg['tx'] = [dict(name=name.upper(), task=task, bus=bus, dbc='tx.dbc', message=name, fd=fd, brs=brs)
                 for name, task, bus, fd, brs in ROUTES]
    path.write_text(json.dumps(cfg))
    for filename in ('producer.c', 'relay.c'):
        source = fixture / filename
        text = source.read_text().replace('#include "project_tokens.h"', '#include "project_tokens.h"\n#include "project_tx.h"')
        if filename == 'producer.c':
            for anchor, name, value in (('PROJECT_INPUT, PROJECT_OUTPUT, 1.0', 'STANDARD', 17),
                                        ('PROJECT_OUTPUT, PROJECT_FAST, 2.0', 'ARBITRATION', 19)):
                text = text.replace(f'    return publish(ctx, {anchor});', f'''    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);
    const uint64_t now = api->now_ns(ctx);
    vclp_status_t tx = project_send_{name}(ctx, now, now + 5'000'000, (uint32_t)(now / 1000), 0, {value});
    if (tx != VCLP_OK && tx != VCLP_BUSY && tx != VCLP_NO_RESOURCE) return tx;
    return publish(ctx, {anchor});'''.replace("5'000'000", "5000000"))
        else:
            text = text.replace('    return api->publish(ctx, OUTPUT, &row);', '''    if (row.quality & 1u) {
        const uint64_t now = api->now_ns(ctx);
        const uint32_t id = (uint32_t)(now / 1000);
        vclp_status_t sent = VCLP_OK;
#if PROJECT_TASK_ID == 10
        /* Event-triggered: transmit only when the calculated signal changes. */
        static double previous = -1.;
        if (value != previous) {
            previous = value;
            sent = project_send_EXTENDED(ctx, now, now + 5000000, id, 0, -(int64_t)value);
        }
#elif PROJECT_TASK_ID == 11
        sent = project_send_FD12(ctx, now, now + 5000000, id, 0, (uint64_t)value);
#elif PROJECT_TASK_ID == 12
        sent = project_send_FD64(ctx, now, now + 5000000, id, 0, (uint64_t)value);
#endif
        if (sent != VCLP_OK && sent != VCLP_BUSY) return sent;
    }
    return api->publish(ctx, OUTPUT, &row);''')
        source.write_text(text)
    return path, cfg


class AuthoredCanTest(TestCase):
    def test_native_transmit_bus_off_arbitration_and_independent_mdf(self):
        with TemporaryDirectory() as directory, ExitStack() as owners:
            root = Path(directory)
            fixture = root / 'fixture'
            copytree('examples/sn01_distributed', fixture)
            path, cfg = instrument_fixture(fixture)
            cfg['tx'].append(cfg['tx'][0] | {'name': 'CONFLICT', 'task': 32})
            path.write_text(json.dumps(cfg))
            with self.assertRaisesRegex(ValueError, 'Conflicting CAN TX owners'):
                build(path, plan_only=True, distributed_plan=True)
            cfg['tx'].pop()
            path.write_text(json.dumps(cfg))
            plan = build(path, plan_only=True, distributed_plan=True)['plan']
            bundle = build(path, placement_plan=plan)
            manifest, definition, _ = verify_local_project(bundle['manifest'])
            model = VirtualECU(14)
            model.boot()
            can = AuthoredCan(14, [BusProfile(1_000_000, 4_000_000, 8)] * 4, definition.descriptor['tx_routes'])
            nodes = {index: owners.enter_context(open_authored_node(
                bundle['manifest'], index, model.nodes[index].boot_id, 20 * MS)) for index in (1, 2)}
            peer = AuthoredPeer(model, 1, 2, definition.catalog, manifest.identity, definition.descriptor['placement'])
            can.bus.schedule_bus_state(2, 40 * MS, off=True)
            can.bus.schedule_bus_state(2, 100 * MS, off=False)
            can.sync(nodes)
            events, received = [], []
            for now in range(20 * MS, 141 * MS, 20 * MS):
                events.extend(can.advance(now, nodes))
                model.run_until(now)
                payload = bytes.fromhex('0004000000000000' if now < 80 * MS else '0008000000000000')
                nodes[1].receive(0, 801, payload, 0, now)
                received.append(RawFrame(nodes[1].boot, 0, len(received) + 1, 0, now, now, 1,
                                         payload, False, False, 801, 8))
                rows = nodes[1].advance(now)
                peer.publish(rows)
                peer.update(nodes[2])
                nodes[2].advance(now)
                for owner in nodes.values():
                    events.extend(can.transfer(owner))
            events.extend(can.advance(145 * MS, nodes))
            sent = [event for event in events if event.state == 'SENT']
            self.assertEqual({event.bus for event in sent}, {0, 1, 2, 3})
            self.assertEqual([event.request.frame.identifier for event in sent if event.bus == 0][:2], [288, 1025])
            self.assertEqual([event.state for event in events if event.request is None], ['BUS_OFF_ENTER', 'RECOVERED'])
            diagnostics = {int(row.split()[0]): list(map(int, row.split()[1:]))
                           for row in nodes[2].request('tx-stats').split('|')[1:]}
            self.assertGreater(diagnostics[11][5], 0)
            self.assertEqual([item.request.frame.payload[0] for item in sent if item.bus == 1], [252, 251])

            encoders = {task: compile_tx(FIXTURE, name, fd=fd, brs=brs) for name, task, _, fd, brs in ROUTES}
            raw = received + [RawFrame(nodes[1 + event.bus // 2].boot, event.bus, i, 0,
                                       event.started_ns, event.time_ns, 1, event.request.frame.payload,
                                       event.request.frame.fd, event.request.frame.brs,
                                       event.request.frame.identifier, event.request.frame.dlc,
                                       event.request.frame.extended, True, event.request.application_request_id)
                              for i, event in enumerate(sent, len(received) + 1)]
            for event in sent:
                task = int(event.request.owner)
                data = event.request.frame.payload
                byte = data[-1] if task in (11, 12) else data[0]
                value = byte - 256 if task == 10 else byte
                self.assertEqual(event.request.frame, encoders[task].encode({'Code': value}))
            raw.sort(key=lambda row: row.rx_ns)
            writer = SegmentWriter(root / 'recording', {})
            try:
                self.assertTrue(writer.submit(Window(raw=tuple(raw), end_ns=145 * MS)))
            finally:
                report = writer.close()
            self.assertEqual(report['status'], 'COMPLETE', report)
            mdf = Mdf(str(root / 'recording' / 'segment_000000.mf4'), convert_after_read=False)
            names = ('BusChannel', 'ID', 'IDE', 'EDL', 'BRS', 'DLC', 'DataLength', 'Dir',
                     'SourceNs', 'ReceiveNs', 'TxRequestId', 'DataBytes')
            observed = [(*map(int, fields[:-1]), bytes(fields[-1])[:int(fields[6])]) for fields in
                        zip(*(mdf.get_channel_data(f'CAN_DataFrame.{name}') for name in names))]
            self.assertEqual(observed, [(item.bus, item.identifier, int(item.extended), int(item.fd), int(item.brs),
                                         item.dlc, len(item.payload), int(item.tx), item.source_ns, item.rx_ns,
                                         item.request_id, item.payload) for item in raw])
            # Let the task run without draining its four-entry native port.
            for now in range(160 * MS, 261 * MS, 20 * MS):
                nodes[1].receive(0, 801, bytes.fromhex('0004000000000000'), 0, now)
                nodes[1].advance(now)
            stats = {int(row.split()[0]): list(map(int, row.split()[1:]))
                     for row in nodes[1].request('tx-stats').split('|')[1:]}
            self.assertEqual(stats[9][7], 4)
            self.assertGreater(stats[9][4], 0)
            can.advance(260 * MS, nodes)
            self.assertTrue(any(event.state == 'EXPIRED' for event in can.transfer(nodes[1])))
            # Queue fresh traffic, replace the native participant and revoke
            # any waiting frames from its old boot before arbitration.
            can.advance(280 * MS, nodes)
            nodes[1].receive(0, 801, bytes.fromhex('0004000000000000'), 0, 280 * MS)
            nodes[1].advance(280 * MS)
            queued = can.transfer(nodes[1])
            self.assertTrue(any(event.state == 'QUEUED' for event in queued))
            replacement = owners.enter_context(open_authored_node(
                bundle['manifest'], 1, 'ab' * 16, 280 * MS, deployment_generation=2))
            self.assertTrue(any(event.state == 'STALE' for event in can.sync({1: replacement, 2: nodes[2]})))
            if evidence := environ.get('VCLP_AUTHORED_CAN_EVIDENCE'):
                Path(evidence).write_text(json.dumps({
                    'deployment': manifest.identity,
                    'owners': {node: {'pid': owner.process.pid, 'boot': owner.boot} for node, owner in nodes.items()},
                    'sent': [asdict(item) | {'payload': item.payload.hex()} for item in raw if item.tx],
                    'capture': report, 'native_rt_b': diagnostics, 'native_rt_a_bounded': stats,
                }, indent=2) + '\n')
