"""Dedicated authored workload. From VCLP: PYTHONPATH=.:tests/virtual_ecu python tests/sil/authored_q4.py --help."""
import argparse
import asyncio
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
from shutil import copytree
import subprocess
from time import monotonic_ns, process_time_ns, sleep
from uuid import UUID, uuid4

from mdfreader import Mdf

from core.datasets.revision import Dataset
from core.time.status import TimeStatus
from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from engineering.sysadmin.restbus_profile import compile_profile
from services.calibration.journal import FileJournal
from services.capture.raw import RawFrame
from services.mdf.segment_writer import SegmentWriter, Window
from services.measurement.acquisition import AcquisitionManager
from services.storage.retention import RetentionProfile, RetentionRequest
from simulation.transports.restbus import Restbus
from simulation.transports.virtual_can import BusProfile
from simulation.virtual_ecu.authored_calibration import AuthoredCalibration
from simulation.virtual_ecu.authored_can import AuthoredCan
from simulation.virtual_ecu.authored_diagnostics import AuthoredDiagnostics
from simulation.virtual_ecu.authored_nodes import open_authored_node, open_authored_peers
from simulation.virtual_ecu.authored_stimulation import AuthoredStimulation
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.reference_network import ReferenceControls, connect, remote_engineering
from simulation.virtual_ecu.reference_sil import authorized
from test_authored_calibration import calibration_fixture
from test_authored_stimulation import typed_stimulation_fixture
from test_restbus import CLASSIC, FD

MS = 1_000_000
SECOND = 1000 * MS


def fixture_for(root, interval):
    fixture = root / 'fixture'
    copytree('examples/sn01_distributed', fixture)
    path = typed_stimulation_fixture(fixture)
    calibration_fixture(fixture)
    cfg = json.loads(path.read_bytes())
    cfg['applications'][0]['inputs'].append('AUX_3')
    (fixture / 'external_classic.dbc').write_text(CLASSIC)
    (fixture / 'external_fd.dbc').write_text(FD)
    cfg['restbus'] = [
        {'name': f'Sensor{bus}', 'bus': bus, 'dbc': dbc, 'message': message,
         'fd': bus >= 2, 'brs': bus >= 2, 'values': {'Demand': 2.} if bus == 0 else {'Code': 21},
         'start_ns': 20 * MS + 1, 'deadline_ns': interval, 'interval_ns': interval,
         'jitter_ns': 0, 'min_event_ns': 0}
        for bus, (dbc, message) in enumerate((('body.dbc', 'Body'), ('external_classic.dbc', 'Slow'),
                                              ('external_fd.dbc', 'Wide'), ('external_fd.dbc', 'Wide')))
    ]
    path.write_text(json.dumps(cfg))
    relay = fixture / 'relay.c'
    relay.write_text(relay.read_text().replace('    double increment;', '''#if PROJECT_TASK_ID == 10
    vclp_value_t reverse = {0};
    if (api->read(ctx, PROJECT_AUX_3, &reverse) == VCLP_OK && (reverse.quality & 1)) value += 1.;
#endif
    double increment;'''))
    return path


def cpu_and_rss(owner):
    path = Path(f'/proc/{owner.process.pid}')
    fields = (path / 'stat').read_text().rsplit(')', 1)[1].split()
    rss = next(line for line in (path / 'status').read_text().splitlines() if line.startswith('VmRSS:'))
    return int(fields[11]) + int(fields[12]), int(rss.split()[1])


OBS_FIELDS = {
    'DispatchNs': 'dispatch_ns', 'SourceNs': 'source_ns', 'Quality': 'quality',
    'Commit': 'commit', 'Release': 'release', 'Type': 'type', 'Generation': 'generation',
    'Node': 'node', 'Core': 'core', 'Task': 'task',
}


def words(values):
    return b''.join(int(value).to_bytes(8, 'little') for value in values)


def readback(directory, names, expected, expected_signals):
    counts = Counter()
    streams = {channel: sha256() for channel in names}
    revisions = set()
    raw_digest = sha256()
    for path in sorted(directory.glob('segment_*.mf4')):
        mdf = Mdf(str(path), convert_after_read=False)
        for channel in names:
            if channel in mdf:
                data = mdf.get_channel_data(channel)
                counts['user'] += len(data)
                prefix = channel + '.ParameterRevision'
                columns = [mdf.get_channel_data(f'{channel}.{name}') for name in OBS_FIELDS]
                provenance = [mdf.get_channel_data(f'{channel}.Boot{offset}') for offset in (0, 8)]
                provenance.extend(mdf.get_channel_data(prefix + str(offset)) for offset in range(0, 32, 8))
                for sample, *fields in zip(data, *columns, *provenance, strict=True):
                    scalar = int.from_bytes(sample.tobytes(), 'little')
                    metadata = fields[:len(OBS_FIELDS)]
                    b0, b8, *revision = fields[len(OBS_FIELDS):]
                    boot = int(b0).to_bytes(8, 'big') + int(b8).to_bytes(8, 'big')
                    digest = b''.join(int(lane).to_bytes(8, 'big') for lane in revision)
                    revisions.add(digest.hex())
                    streams[channel].update(words((scalar, *metadata)) + boot + digest)
        if 'CAN_DataFrame.ID' in mdf:
            fields = ('BusChannel', 'ID', 'DLC', 'DataLength', 'Dir', 'SourceNs', 'ReceiveNs',
                      'IDE', 'EDL', 'BRS', 'DataBytes')
            for sample in zip(*(mdf.get_channel_data(f'CAN_DataFrame.{key}') for key in fields)):
                counts['raw'] += 1
                raw_digest.update(raw_bytes(sample))
    return {'native_rows': counts['user'], 'raw_rows': counts['raw'], 'dataset_revisions': sorted(revisions),
            'all_raw_fields_match': raw_digest.hexdigest() == expected.hexdigest(),
            'all_native_fields_match': all(streams[channel].digest() == expected_signals[channel].digest()
                                           for channel in names)}


def raw_bytes(row):
    fields, payload = row[:-1], row[-1]
    return words(fields) + bytes(payload)[:int(fields[3])]


def run(root, duration, interval, mode):
    path = fixture_for(root, interval)
    plan = build(path, plan_only=True, distributed_plan=True)['plan']
    bundle = build(path, placement_plan=plan)
    manifest, project, _ = verify_local_project(bundle['manifest'])
    model = VirtualECU(97)
    model.boot()
    with ExitStack() as owners:
        nodes = {index: owners.enter_context(open_authored_node(
            bundle['manifest'], index, model.nodes[index].boot_id, 20 * MS)) for index in (1, 2)}
        peers = open_authored_peers(model, project, manifest)
        objects = {row['name']: row['object_id'] for row in json.loads(project.catalog.export())['objects']}
        identities = [objects['App.Output'], objects['Relay.Consumer']]
        slots = {key: project.catalog.handle(key).index for key in identities}
        acquisition = AcquisitionManager((model.nodes[0].boot_id, 1), slots.values(), authorized)
        controls = ReferenceControls(acquisition, slots, None, ())
        cal = AuthoredCalibration(project.catalog, project.dataset, nodes, authorize=authorized,
                                  journal=FileJournal(root / 'calibration.jsonl'))
        controls.service = cal.service
        stim = controls.stimulation = AuthoredStimulation(
            project, manifest, authorize=lambda actor, op, key: authorized(actor.principal, op, key))
        loop, endpoint, credentials, _ = owners.enter_context(
            remote_engineering(controls, root, model, None, project.catalog, 1))

        def call(action, *args, **kwargs):
            return loop.run_until_complete(asyncio.to_thread(action, *args, **kwargs))

        measurement, _ = call(connect, endpoint, credentials, 'reader')
        telemetry, _ = call(connect, endpoint, credentials, 'reader')
        operator, _ = call(connect, endpoint, credentials, 'operator')
        for client in (measurement, telemetry, operator):
            owners.enter_context(client)
        for key in identities:
            call(measurement.call, 'subscribe', object_id=key, depth=64)
        call(telemetry.call, 'telemetry-attach', objects=identities)
        call(operator.call, 'stim-start', object=objects['CAN.Input'], priority=1,
             ttl_ns=2 * SECOND, points=[[0, 4.], [SECOND, 5.]])
        profile = compile_profile(json.loads(path.read_bytes())['restbus'], path.parent)
        external = {message.route.key: message.route.owner for message in profile}
        can = AuthoredCan(97, [BusProfile(1_000_000, 4_000_000, 8)] * 4,
                          project.descriptor['tx_routes'], restbus_owners=external)
        restbus = Restbus(can.bus, seed=97)
        first = profile[0].start_ns
        for message in profile:
            restbus.configure(message.route, message.values, message.start_ns)
        can.sync(nodes)
        nodes[1].receive(0, 801, profile[0].route.codec.encode(profile[0].values).payload, 0, 20 * MS)

        base = project.dataset
        parameters = json.loads(base.serialized)['parameters']
        parameters[objects['App.CURVE']]['values'] = [4, 6]
        parameters[objects['App2.MAP']]['values'] = [[3, 5], [5, 7]]
        parameters[objects['App3.STEP']] = 2.
        tuned = Dataset.create(project.catalog, parameters)
        names = {project.catalog.handle(key).index: name for name, key in objects.items()} | stim.names
        retention = RetentionProfile.admit({'bytes': 1024**3, 'bytes_per_second': 4 * 1024**2, 'event_slots': 2}, root)
        recording = root / 'recording'
        writer = SegmentWriter(recording, names, depth=8, window_limit=8192, catalog=project.catalog,
                               datasets=(base, tuned), dataset_group=UUID(int=97), retention_profile=retention,
                               session_context={'boot': model.nodes[0].boot_id, 'started_ns': 0,
                                                'catalog_generation': 1, 'deployment': manifest.identity})
        owners.callback(lambda: None if writer.closed else writer.close())
        controls.authored_diagnostics = AuthoredDiagnostics(nodes, model, can, writer)
        raw_hash = sha256()
        signals = {name: sha256() for name in names.values()}
        raw, outputs, losses, deliveries = [], [], Counter(), Counter()
        event_counts = Counter()
        parties = {node: cpu_and_rss(owner) for node, owner in nodes.items()}
        peak_rss = {node: sample[1] for node, sample in parties.items()}
        offered_rows = raw_count = late_peak = 0
        def capture_bus(events):
            nonlocal raw_count
            for event in events:
                if event.request is None:
                    continue
                request = event.request
                external_frame = request.owner.startswith('restbus:')
                event_counts[('restbus' if external_frame else 'ecu') + ':' + event.state] += 1
                if event.state != 'SENT':
                    continue
                frame = request.frame
                if external_frame and event.bus == 0 and event.rx == 'RX_DELIVERED':
                    nodes[1].receive(0, frame.identifier, frame.payload, 0, event.time_ns)
                from_node = nodes[1 + event.bus // 2]
                raw_count += 1
                raw.append(RawFrame(from_node.boot, event.bus, raw_count, 0, event.started_ns, event.time_ns,
                                    int(event.rx == 'RX_DELIVERED'), frame.payload, frame.fd, frame.brs,
                                    frame.identifier, frame.dlc, frame.extended, not external_frame,
                                    request.application_request_id or 0))

        def flush(stamp):
            nonlocal offered_rows
            offered_rows += len(outputs)
            if writer.submit(Window(tuple(outputs), raw=tuple(raw), end_ns=stamp)):
                for row in outputs:
                    values = (row.bits, *(getattr(row, field) for field in OBS_FIELDS.values()))
                    signals[names[row.slot]].update(words(values) + row.boot + row.parameter_revision)
                for row in raw:
                    raw_hash.update(raw_bytes((row.bus, row.identifier, row.dlc, len(row.payload), row.tx,
                                              row.source_ns, row.rx_ns, row.extended, row.fd, row.brs, row.payload)))
            outputs.clear()
            raw.clear()

        cpu_start, start = process_time_ns(), monotonic_ns()
        for stamp in range(20 * MS, duration + 1, 20 * MS):
            if mode == 'paced':
                deadline = start + stamp - 20 * MS
                slack = deadline - monotonic_ns()
                if slack > 0:
                    sleep(slack / SECOND)
                late_peak = max(late_peak, monotonic_ns() - deadline)
            controls.tick = stamp
            if stamp == SECOND:
                writer.request_retention(RetentionRequest('trigger', 'authored-q4', stamp))
                clock = TimeStatus(UUID(int=97), 1, UUID(hex=model.nodes[0].boot_id), 1, 'LOCKED', 100, stamp)
                tx = cal.service.stage(uuid4(), 'operator', base.identity, tuned, stamp)
                cal.prepare_transaction(tx, stamp, clock)
                cal.arm_transaction(tx, now=stamp, stamp=stamp + 20 * MS, clock=clock,
                                    participant_times={1: clock, 2: clock}, deadline=stamp + 20 * MS,
                                    min_lead=MS, max_uncertainty=1000, max_sync_age=100 * MS)
            if stamp == SECOND + 20 * MS:
                cal.activate_transaction(tx, stamp, clock, {1: clock, 2: clock})
                assert cal.revision() == tuned.identity
            capture_bus(restbus.advance(stamp))
            stim.apply(nodes, stamp)
            model.run_until(stamp)
            for index, owner in nodes.items():
                for peer in peers:
                    if peer.destination == index:
                        peer.update(owner)
                batch = owner.advance(stamp)
                controls.authored_diagnostics.observe(batch)
                for peer in peers:
                    if peer.source == index:
                        peer.publish(batch)
                outputs.extend(batch)
                outputs.extend(stim.capture(owner, batch))
                for row in batch:
                    acquisition.publish(acquisition.incarnation, row.slot, row.source_ns, row, now_ns=stamp)
                for event in can.transfer(owner):
                    event_counts['ecu:' + event.state] += 1
            if stamp % (100 * MS) == 0:
                flush(stamp)
            if stamp % (200 * MS) == 0:
                remote = call(telemetry.call, 'telemetry-poll')['observations']
                for identity in identities:
                    measured = call(measurement.call, 'measure', object_id=identity)
                    assert remote[identity]['samples'] == measured['samples']
                    deliveries[identity] += len(measured['samples'])
                    losses[identity] += measured['dropped'] + remote[identity]['dropped']
                for node, owner in nodes.items():
                    peak_rss[node] = max(peak_rss[node], cpu_and_rss(owner)[1])
        wall_ns = monotonic_ns() - start
        cpu_ns = process_time_ns() - cpu_start
        diagnostics = call(measurement.call, 'diagnostics', scope='authored')
        assert {task['core'] for node in diagnostics['nodes'].values() for task in node['tasks'].values()} == {0, 1, 2, 3}
        assert diagnostics['recording']['open'] and len(diagnostics['can']) == 4
        checkpoints = {node: cpu_and_rss(owner)[0] - parties[node][0] for node, owner in nodes.items()}
        shutdown = monotonic_ns()
        for key in external:
            restbus.enable(key, False)
        capture_bus(restbus.advance(duration + 20 * MS))
        if raw:
            flush(duration + 20 * MS)
        recorded = writer.close()
        drain_ns = monotonic_ns() - shutdown
        verified = readback(recording, names.values(), raw_hash, signals)
        assert not recorded.get('error'), recorded
        assert verified['all_raw_fields_match'] and verified['all_native_fields_match'], verified
        assert verified['native_rows'] == offered_rows - recorded['dropped_observations']
        assert verified['raw_rows'] == raw_count - recorded['dropped_raw']
        assert set(verified['dataset_revisions']) == {base.identity, tuned.identity}
        assert all(deliveries.values())
        return {'source': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                'profile': 'Q4', 'mode': mode, 'logical_ns': duration, 'wall_ns': wall_ns,
                'restbus_interval_ns': interval, 'offered_external': 4 * (1 + (duration - first) // interval),
                'raw_frames_per_wall_second': raw_count * SECOND / wall_ns, 'native_observations_offered': offered_rows,
                'peak_pacing_lateness_ns': late_peak, 'system_cpu_ns': cpu_ns, 'rt_cpu_ticks': checkpoints,
                'system_process_peak_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                'rt_peak_sampled_rss_kib': peak_rss, 'cpu_ticks_per_second': os.sysconf('SC_CLK_TCK'),
                'recording_filesystem': subprocess.check_output(['stat', '-f', '-c', '%T', root], text=True).strip(),
                'drain_ns': drain_ns, 'buses': can.bus.diagnostics(), 'bus_events': event_counts,
                'nodes': {index: {'pid': owner.process.pid, 'boot': owner.boot, 'cores': sorted(set(owner.tasks.values()))}
                          for index, owner in nodes.items()}, 'deployment': manifest.identity,
                'measurement_and_telemetry_delivered_each': deliveries, 'consumer_drops': losses,
                'recorded': recorded, 'independent_readback': verified, 'live_diagnostics': diagnostics}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--duration-s', type=int, default=8, choices=range(3, 61), metavar='3..60')
    parser.add_argument('--interval-us', type=int, default=4000, choices=range(100, 20001), metavar='100..20000')
    parser.add_argument('--mode', choices=('logical', 'paced'), default='paced')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    report = run(args.out, args.duration_s * SECOND, args.interval_us * 1000, args.mode)
    (args.out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
