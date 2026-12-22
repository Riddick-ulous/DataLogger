"""Loopback Engineering stimulation, native CAN TX and independent MDF input views."""
import asyncio
from collections import defaultdict
from contextlib import ExitStack
from dataclasses import asdict
import json
from os import environ
from pathlib import Path
from shutil import copytree
from struct import unpack
from tempfile import TemporaryDirectory
from unittest import TestCase
from uuid import UUID

from mdfreader import Mdf

from core.can.dbc_tx import compile_tx
from core.can.frame import CanFrame
from engineering.network.client import RemoteError
from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from engineering.ui.desktop_services import DesktopServices, device_record
from services.calibration.local import LocalCalibration
from services.capture.raw import RawFrame
from services.mdf.segment_writer import SegmentWriter, Window
from services.measurement.acquisition import AcquisitionManager
from simulation.transports.restbus import ReplayFrame, Restbus, Route
from simulation.transports.virtual_can import BusProfile
from simulation.virtual_ecu.authored_can import AuthoredCan
from simulation.virtual_ecu.authored_nodes import open_authored_node, open_authored_peers
from simulation.virtual_ecu.authored_stimulation import AuthoredStimulation
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.reference_network import ReferenceControls, connect, remote_engineering
from simulation.virtual_ecu.reference_sil import authorized
from test_authored_can import instrument_fixture

MS = 1_000_000


def typed_stimulation_fixture(fixture):
    path, cfg = instrument_fixture(fixture)
    cfg['stimulation'] = ['INPUT', 'FAST', 'AUX_1']
    cfg['outputs'][0]['kind'] = 'u32'
    path.write_text(json.dumps(cfg))
    producer = fixture / 'producer.c'
    producer.write_text(producer.read_text().replace('    memcpy(&row.bits, &value, sizeof(value));', '''
    if (output == PROJECT_FAST) {
        row.type = 5;
        row.bits = (uint32_t)value;
    } else {
        memcpy(&row.bits, &value, sizeof(value));
    }'''))
    relay = fixture / 'relay.c'
    relay.write_text(relay.read_text().replace('    memcpy(&addition, &fast.bits, sizeof(addition));',
                                               '    addition = (double)fast.bits;'))
    return path


class AuthoredStimulationTest(TestCase):
    def test_native_stimulation_restbus_and_mdf(self):
        with TemporaryDirectory() as directory, ExitStack() as owners:
            root = Path(directory)
            fixture = root / 'fixture'
            copytree('examples/sn01_distributed', fixture)
            path = typed_stimulation_fixture(fixture)
            plan = build(path, plan_only=True, distributed_plan=True)['plan']
            bundle = build(path, placement_plan=plan)
            manifest, project, _ = verify_local_project(bundle['manifest'])
            model = VirtualECU(55)
            model.boot()
            nodes = {index: owners.enter_context(open_authored_node(
                bundle['manifest'], index, model.nodes[index].boot_id, 20 * MS)) for index in (1, 2)}
            peer, = open_authored_peers(model, project, manifest)
            controls = ReferenceControls(AcquisitionManager((model.nodes[0].boot_id, 1), (), authorized), {}, None, ())
            controls.service = LocalCalibration(project.catalog, project.dataset, nodes[1],
                                                authorize=authorized, journal=lambda _: None)
            stim = controls.stimulation = AuthoredStimulation(
                project, manifest, authorize=lambda actor, op, key: authorized(actor.principal, op, key))
            loop, endpoint, credentials, _ = owners.enter_context(
                remote_engineering(controls, root, model, None, project.catalog, 1))

            def call(action, *args, **kwargs):
                return loop.run_until_complete(asyncio.to_thread(action, *args, **kwargs))

            desktop = DesktopServices()
            owners.callback(desktop.close_stimulation)
            reader, device = call(connect, endpoint, credentials, 'reader')
            competing, _ = call(connect, endpoint, credentials, 'operator')
            for client in (reader, competing):
                owners.enter_context(client)
            objects = {row['name']: row['object_id'] for row in json.loads(project.catalog.export())['objects']}
            controls.tick = 20 * MS

            def start(client, name, points, *, priority=1, ttl=110, linear=False):
                fields = dict(object=objects[name], priority=priority, points=points, ttl_ns=ttl * MS, linear=linear)
                if client is desktop:
                    return call(desktop.stimulation_request, device_record(device), credentials['operator'],
                                'stim-start', **fields)['source_id']
                return call(client.call, 'stim-start', **fields)['source_id']

            with self.assertRaises(RemoteError):
                start(reader, 'CAN.Input', [[0, 9.0]])
            ramp = start(desktop, 'CAN.Input', [[0, 8.], [40 * MS, 12.]], linear=True)
            fixed = start(desktop, 'Source.Fast', [[0, 7], [40 * MS, 10]], ttl=55)
            piecewise = start(desktop, 'Relay.Local', [[0, 12.], [40 * MS, 14.]])
            with self.assertRaisesRegex(RemoteError, 'Equal-priority'):
                start(competing, 'Relay.Local', [[0, 1.]])
            with self.assertRaises(RemoteError):
                start(desktop, 'Source.Fast', [[0, -1]])
            override = start(competing, 'Relay.Local', [[0, 18.]], priority=2)

            codec = compile_tx((fixture / 'body.dbc').read_text(), 'Body')
            external = 'restbus:body'
            bus_key = (0, codec.identifier, codec.extended)
            can = AuthoredCan(55, [BusProfile(1_000_000, 4_000_000, 8)] * 4,
                              project.descriptor['tx_routes'], restbus_owners={bus_key: external})
            restbus = Restbus(can.bus, seed=55)
            restbus.configure(Route(0, external, codec, MS, interval_ns=20 * MS),
                              {'Demand': 2.}, 39 * MS)
            can.sync(nodes)
            rows, views, raw, sent = [], [], [], []

            def io(when):
                for event in restbus.advance(when):
                    if event.state != 'SENT':
                        continue
                    request = event.request
                    frame = request.frame
                    rx_external = request.owner.startswith('restbus:')
                    sent.append((event.time_ns, event.bus, request.owner, frame.payload))
                    if rx_external and event.rx == 'RX_DELIVERED' and event.bus == 0:
                        nodes[1].receive(0, frame.identifier, frame.payload, 0, event.time_ns)
                    native = nodes[1 + event.bus // 2]
                    raw.append(RawFrame(native.boot, event.bus, len(raw) + 1, 0, event.started_ns,
                                        event.time_ns, 1, frame.payload, frame.fd, frame.brs, frame.identifier,
                                        frame.dlc, frame.extended, not rx_external, request.application_request_id or 0))

            for now in range(20 * MS, 141 * MS, 20 * MS):
                controls.tick = now
                if now == 20 * MS:
                    nodes[1].receive(0, 801, codec.encode({'Demand': 2.}).payload, 0, now)
                io(now)
                model.run_until(now)
                if now == 80 * MS:
                    competing.__exit__()
                    # Run the existing owner event loop so disconnect revokes its selection.
                    for _ in range(8):
                        if call(reader.call, 'stim-status', object=objects['Relay.Local'])['source_id'] == piecewise:
                            break
                    else:
                        self.fail('Engineering disconnect did not clear the winning override')
                stim.apply(nodes, now)
                for index, owner in nodes.items():
                    if index == 2:
                        peer.update(owner)
                    batch = owner.advance(now)
                    if index == 1:
                        peer.publish(batch)
                    rows.extend(batch)
                    views.extend(stim.capture(owner, batch))
                    can.transfer(owner)
            io(145 * MS)

            by_view = {(stim.names[row.slot], row.dispatch_ns): row for row in views}
            pick = lambda signal, when: by_view[signal, when * MS].input_origin
            left = 'Stimulation.RT1.Task9.CAN.Input'
            right = 'Stimulation.RT2.Task11.Source.Fast'
            aux = 'Stimulation.RT2.Task11.Relay.Local'
            self.assertEqual(pick(left, 40).override_id, ramp)
            self.assertEqual(unpack('<d', pick(left, 40).effective_bits.to_bytes(8, 'little')), (10.,))
            self.assertEqual(unpack('<d', pick(left, 40).bits.to_bytes(8, 'little')), (2.,))
            self.assertEqual((pick(right, 60).override_id, pick(right, 60).effective_bits), (fixed, 10))
            self.assertEqual(pick(right, 100).override_id, 0)
            self.assertEqual(pick(aux, 100).override_id, piecewise)
            self.assertEqual(pick(aux, 60).override_id, override)
            self.assertEqual(pick(left, 140).override_id, 0)
            self.assertTrue(pick(right, 60).effective_quality & 64)
            self.assertTrue(any(bus == 2 and int(owner) == 11 and payload[-1] == 29
                                for _, bus, owner, payload in sent if not owner.startswith('restbus:')))
            self.assertTrue(any(owner == external for _, _, owner, _ in sent))

            channels = {project.catalog.handle(key).index: name for name, key in objects.items()} | stim.names
            writer = SegmentWriter(root / 'mdf', channels)
            try:
                self.assertTrue(writer.submit(Window(tuple(rows + views), raw=tuple(raw), end_ns=145 * MS)))
            finally:
                report = writer.close()
            self.assertEqual(report['status'], 'COMPLETE')
            data = Mdf(str(root / 'mdf' / 'segment_000000.mf4'), convert_after_read=False)
            grouped = defaultdict(list)
            for view in views:
                grouped[stim.names[view.slot]].append(view.input_origin)
            fields = (
                ('OriginalInputBits', 'bits'), ('OriginalInputSourceNs', 'source_ns'),
                ('OriginalInputQuality', 'quality'), ('OriginalInputOverrideId', 'override_id'),
                ('EffectiveInputBits', 'effective_bits'), ('EffectiveInputSourceNs', 'effective_source_ns'),
                ('EffectiveInputQuality', 'effective_quality'),
            )
            for name, origins in grouped.items():
                for field, attr in fields:
                    self.assertEqual(list(map(int, data.get_channel_data(f'{name}.{field}'))),
                                     [getattr(row, attr) for row in origins])
            bus_fields = ('BusChannel', 'ID', 'DLC', 'DataLength', 'Dir', 'ReceiveNs', 'DataBytes')
            frames = list(zip(*(data.get_channel_data(f'CAN_DataFrame.{key}') for key in bus_fields)))
            self.assertEqual(len(frames), len(raw))
            self.assertEqual([bool(frame[4]) for frame in frames], [record.tx for record in raw])
            prior = [frame for frame in frames if not frame[4]]
            restored = [ReplayFrame(int(frame[5]) - int(prior[0][5]), int(frame[0]),
                                    CanFrame(int(frame[1]), bytes(frame[6])[:int(frame[3])], int(frame[2])))
                        for frame in prior]
            restbus.enable(bus_key, False)
            restbus.replay(external, restored, start_ns=160 * MS, deadline_ns=MS)
            replayed = [event for event in restbus.advance(280 * MS) if event.state == 'SENT']
            self.assertEqual([event.request.frame for event in replayed], [item.frame for item in restored])

            controls.tick = 280 * MS
            start(desktop, 'Relay.Local', [[0, 15.]])
            stim.apply(nodes, 280 * MS)
            retired = nodes[2].process
            retired.kill()
            retired.wait(5)
            nodes[2] = owners.enter_context(open_authored_node(bundle['manifest'], 2, UUID(int=727).hex, 300 * MS))
            controls.tick = 300 * MS
            stim.apply(nodes, 300 * MS)
            self.assertIsNone(call(reader.call, 'stim-status', object=objects['Relay.Local'])['source_id'])
            if evidence := environ.get('VCLP_AUTHORED_STIM_EVIDENCE'):
                Path(evidence).write_text(json.dumps({'deployment': manifest.identity,
                    'origins_verified': len(views), 'restbus_replayed_frames': len(replayed),
                    'recorded_tx': sum(frame.tx for frame in raw),
                    'native_results': {name: asdict(value.input_origin) for (name, stamp), value in by_view.items()
                                       if stamp == 60 * MS}}, indent=2) + '\n')
