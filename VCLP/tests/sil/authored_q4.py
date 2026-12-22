"""Dedicated authored workload. From VCLP: PYTHONPATH=.:tests/virtual_ecu python tests/sil/authored_q4.py --help."""
import argparse
import asyncio
from errno import ENOSPC
from collections import Counter
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
from shutil import copytree
from struct import pack
import subprocess
from time import monotonic_ns, process_time_ns, sleep
from uuid import UUID, uuid4

from mdfreader import Mdf

from core.datasets.revision import Dataset
from core.catalog.catalog import canonical_bytes
from core.time.status import TimeStatus
from engineering.sysadmin.project import build
from engineering.sysadmin.project_process import verify_local_project
from engineering.sysadmin.restbus_profile import compile_profile
from services.calibration.journal import FileJournal
from services.capture.raw import RawFrame
from services.mdf.segment_writer import SegmentWriter, Window
from services.measurement.acquisition import AcquisitionManager
from services.storage.retention import RetentionProfile, RetentionRequest
from services.session.library import open_session
from services.logging.trigger import WINDOW_NS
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


def fixture_for(root, interval, cadence, extra_outputs=0):
    fixture = root / 'fixture'
    copytree('examples/sn01_distributed', fixture)
    path = typed_stimulation_fixture(fixture)
    calibration_fixture(fixture)
    cfg = json.loads(path.read_bytes())
    cfg['applications'][0]['inputs'].append('AUX_3')
    # Each lane has its own admitted DBC RX route and actual native consumer.
    cfg['extra_rx'] = [
        {'bus': bus, 'dbc': dbc, 'message': message, 'signal': 'Code', 'fd': bus >= 2}
        for bus, dbc, message in ((1, 'external_classic.dbc', 'Slow'), (2, 'external_fd.dbc', 'Wide'),
                                  (3, 'external_fd.dbc', 'Wide'))
    ]
    for app_index, signal in enumerate(('INPUT_2', 'INPUT_3', 'INPUT_4')):
        cfg['applications'][app_index]['inputs'].append(signal)
    cfg['stimulation'].extend(('INPUT_2', 'INPUT_3', 'INPUT_4'))
    cfg['tasks'][0]['period_ns'] = cadence
    cfg['log_rate_limit'] = 4096
    cfg['log_interval_ns'] = 20 * MS
    extra = [{'token': f'CAPACITY_{index:02d}', 'name': f'Source.Capacity{index:02d}', 'kind': 'f64'}
             for index in range(extra_outputs)]
    cfg['outputs'].extend(extra)
    cfg['log_channels'].extend(item['token'] for item in extra)
    cfg['log_channel_limit'] = max(16, len(cfg['log_channels']))
    if cadence < 20 * MS:
        # Keep cyclic CAN ownership on the slower releases. The fast task
        # independently publishes to the peer at the requested cadence.
        cfg['tx'] = [entry for entry in cfg['tx'] if entry['task'] != 32]
        source = fixture / 'producer.c'
        text = source.read_text()
        start = text.index('    const vclp_api_v1_t* api', text.index('static vclp_status_t fast'))
        end = text.index('    return publish', start)
        source.write_text(text[:start] + text[end:])
    (fixture / 'external_classic.dbc').write_text(CLASSIC)
    (fixture / 'external_fd.dbc').write_text(FD)
    cfg['restbus'] = [
        {'name': f'Sensor{bus}', 'bus': bus, 'dbc': dbc, 'message': message,
         'fd': bus >= 2, 'brs': bus >= 2, 'values': {'Demand': 2.} if bus == 0 else {'Code': 21},
         'start_ns': cadence + 1, 'deadline_ns': interval, 'interval_ns': interval,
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
#if PROJECT_TASK_ID == 10
    const uint32_t sensor = PROJECT_INPUT_2;
#elif PROJECT_TASK_ID == 11
    const uint32_t sensor = PROJECT_INPUT_3;
#else
    const uint32_t sensor = PROJECT_INPUT_4;
#endif
    vclp_value_t sensed = {0};
    if (api->read(ctx, sensor, &sensed) == VCLP_OK) {
        double physical;
        memcpy(&physical, &sensed.bits, sizeof(physical));
        value += physical / 32.;
    }
    double increment;'''))
    if cadence < 20 * MS:
        source = fixture / 'producer.c'
        source.write_text(source.read_text().replace('        row.type = 5;', f'''        row.source_ns = api->now_ns(ctx);
        row.source_seq = (uint32_t)(row.source_ns / {cadence});
        row.type = 5;'''))
    if extra:
        source = fixture / 'producer.c'
        tokens = ', '.join(f'PROJECT_{item["token"]}' for item in extra)
        source.write_text(source.read_text().replace('    return api->publish(ctx, output, &row);', f'''
    if (output == PROJECT_OUTPUT) {{
        static const uint32_t fanout[] = {{{tokens}}};
        for (size_t i = 0; i < sizeof(fanout) / sizeof(*fanout); ++i) {{
            vclp_value_t derived = row;
            const double adjusted = value + (double)i;
            memcpy(&derived.bits, &adjusted, sizeof(adjusted));
            const vclp_status_t result = api->publish(ctx, fanout[i], &derived);
            if (result != VCLP_OK) return result;
        }}
    }}
    return api->publish(ctx, output, &row);'''))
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


def readback(session, names, expected, expected_signals):
    counts = Counter()
    streams = {channel: sha256() for channel in names}
    revisions = set()
    raw_digest = sha256()
    for entry in session.manifest['segments']:
        mdf = Mdf(str(session.segment(entry)), convert_after_read=False)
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


def run(root, duration, interval, mode, cadence=20 * MS, extra_outputs=0, faults=False):
    if faults and not 4 * SECOND <= duration <= 6 * SECOND:
        raise ValueError('Fault qualification uses the bounded 4–6 s injected scenario')
    path = fixture_for(root, interval, cadence, extra_outputs)
    plan = build(path, plan_only=True, distributed_plan=True)['plan']
    bundle = build(path, placement_plan=plan)
    manifest, project, _ = verify_local_project(bundle['manifest'])
    model = VirtualECU(97)
    model.boot()
    if faults:
        model.schedule_fault(1400 * MS, 1, 'link_down', peer=2)
        model.schedule_fault(1600 * MS, 1, 'link_up', peer=2)
        model.schedule_fault(1400 * MS, 2, 'link_down', peer=1)
        model.schedule_fault(1600 * MS, 2, 'link_up', peer=1)
    with ExitStack() as owners:
        nodes = {index: owners.enter_context(open_authored_node(
            bundle['manifest'], index, model.nodes[index].boot_id, cadence)) for index in (1, 2)}
        peers = open_authored_peers(model, project, manifest)
        objects = {row['name']: row['object_id'] for row in json.loads(project.catalog.export())['objects']}
        identities = [objects[name] for name in ('App.Output', 'Relay.Consumer', 'Source.Fast')]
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
            call(measurement.call, 'subscribe', object_id=key, depth=64, interval_ns=20 * MS)
        call(telemetry.call, 'telemetry-attach', objects=identities, interval_ns=20 * MS)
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
        def deliver(bus, frame, stamp):
            flags = int(frame.extended) | (4 if frame.fd else 0) | (8 if frame.brs else 0)
            nodes[1 + bus // 2].receive(bus, frame.identifier, frame.payload, flags, stamp)

        for entry in profile:
            deliver(entry.route.bus, entry.route.codec.encode(entry.values), cadence)

        base = project.dataset
        parameters = json.loads(base.serialized)['parameters']
        parameters[objects['App.CURVE']]['values'] = [4, 6]
        parameters[objects['App2.MAP']]['values'] = [[3, 5], [5, 7]]
        parameters[objects['App3.STEP']] = 2.
        tuned = Dataset.create(project.catalog, parameters)
        names = {project.catalog.handle(key).index: name for name, key in objects.items()} | stim.names
        retention = RetentionProfile.admit({'bytes': 1024**3, 'bytes_per_second': 4 * 1024**2, 'event_slots': 2}, root)
        recording = root / 'recording'
        successful_before_fault = 10
        opened = 0

        def inject_storage(stage):
            nonlocal opened
            if stage == 'after_open_sync':
                opened += 1
                if opened > successful_before_fault:
                    raise OSError(ENOSPC, 'injected capacity exhaustion before manifest commitment')

        writer = SegmentWriter(recording, names, depth=8, window_limit=8192, catalog=project.catalog,
                               datasets=(base, tuned), dataset_group=UUID(int=97), retention_profile=retention,
                               stage_hook=inject_storage if faults else None,
                               session_context={'boot': model.nodes[0].boot_id, 'started_ns': cadence,
                                                'catalog_generation': 1, 'deployment': manifest.identity})
        owners.callback(lambda: None if writer.closed else writer.close())
        controls.authored_diagnostics = AuthoredDiagnostics(nodes, model, can, writer, calibration=cal)
        raw_hash = sha256()
        signals = {name: sha256() for name in names.values()}
        raw, outputs, losses, deliveries = [], [], Counter(), Counter()
        event_counts = Counter()
        expiry_reasons = Counter()
        parties = {node: cpu_and_rss(owner) for node, owner in nodes.items()}
        peak_rss = {node: sample[1] for node, sample in parties.items()}
        offered_rows = raw_count = late_peak = committed_rows = admitted_windows = 0
        fault_outcomes = Counter()
        native_rx = Counter()
        rx_views = Counter()
        task_samples, task_commits = Counter(), Counter()
        can_signals = {name: index for index, name in enumerate(('Input', 'Input2', 'Input3', 'Input4'))}
        trigger_at = WINDOW_NS + cadence if duration >= 2 * WINDOW_NS + cadence else SECOND
        prepare_at = SECOND
        activation_at = cadence + ((prepare_at + MS - cadence + 40 * MS - 1) // (40 * MS)) * (40 * MS)
        settle_ns = max(cadence, interval)
        window_ns = max(cadence, 100 * MS if interval < MS else 200 * MS)
        if duration % cadence or window_ns % cadence:
            raise ValueError('Workload duration and capture cadence must align with the owner tick')
        def capture_bus(events):
            nonlocal raw_count
            for event in events:
                if event.request is None:
                    continue
                request = event.request
                external_frame = request.owner.startswith('restbus:')
                event_counts[('restbus' if external_frame else 'ecu') + ':' + event.state] += 1
                if event.state == 'EXPIRED' and external_frame:
                    duration_ns = can.bus.buses[event.bus].profile.duration(request.frame)
                    reason = ('insufficient_at_enqueue' if request.ready_ns + duration_ns > request.deadline_ns
                              else 'arbitration_or_bus_wait')
                    expiry_reasons[f'bus{event.bus}:{reason}'] += 1
                if event.state != 'SENT':
                    continue
                frame = request.frame
                if external_frame and event.rx == 'RX_DELIVERED' and event.time_ns <= duration:
                    deliver(event.bus, frame, event.time_ns)
                    native_rx[event.bus] += 1
                from_node = nodes[1 + event.bus // 2]
                raw_count += 1
                raw.append(RawFrame(from_node.boot, event.bus, raw_count, 0, event.started_ns, event.time_ns,
                                    int(event.rx == 'RX_DELIVERED'), frame.payload, frame.fd, frame.brs,
                                    frame.identifier, frame.dlc, frame.extended, not external_frame,
                                    request.application_request_id or 0))

        def flush(stamp):
            nonlocal offered_rows, committed_rows, admitted_windows
            offered_rows += len(outputs)
            admitted = writer.submit(Window(tuple(outputs), raw=tuple(raw), end_ns=stamp))
            if admitted:
                admitted_windows += 1
                committed_rows += len(outputs)
            if admitted and (not faults or admitted_windows <= successful_before_fault):
                for row in outputs:
                    values = (row.bits, *(getattr(row, field) for field in OBS_FIELDS.values()))
                    signals[names[row.slot]].update(words(values) + row.boot + row.parameter_revision)
                for row in raw:
                    raw_hash.update(raw_bytes((row.bus, row.identifier, row.dlc, len(row.payload), row.tx,
                                              row.source_ns, row.rx_ns, row.extended, row.fd, row.brs, row.payload)))
            outputs.clear()
            raw.clear()

        cpu_start, start = process_time_ns(), monotonic_ns()
        for stamp in range(cadence, duration + 1, cadence):
            if mode == 'paced':
                deadline = start + stamp - cadence
                slack = deadline - monotonic_ns()
                if slack > 0:
                    sleep(slack / SECOND)
                late_peak = max(late_peak, monotonic_ns() - deadline)
            controls.tick = stamp
            if stamp == trigger_at:
                writer.request_retention(RetentionRequest('trigger', 'authored-q4', stamp))
            if stamp == prepare_at:
                clock = TimeStatus(UUID(int=97), 1, UUID(hex=model.nodes[0].boot_id), 1, 'LOCKED', 100, stamp)
                tx = cal.service.stage(uuid4(), 'operator', base.identity, tuned, stamp)
                cal.prepare_transaction(tx, stamp, clock)
                cal.arm_transaction(tx, now=stamp, stamp=activation_at, clock=clock,
                                    participant_times={1: clock, 2: clock}, deadline=activation_at,
                                    min_lead=MS, max_uncertainty=1000, max_sync_age=100 * MS)
            if stamp == activation_at:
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
                task_samples.update(row.task for row in batch)
                task_commits.update({row.task for row in batch})
                if faults:
                    for row in batch:
                        if row.task == 12 and 1400 * MS <= stamp < 1600 * MS and not row.quality & 1:
                            fault_outcomes['rt_b_invalid_while_partitioned'] += 1
                        if row.task == 12 and stamp >= 1800 * MS and row.quality & 1:
                            fault_outcomes['rt_b_valid_after_rejoin'] += 1
                        if row.task == 9 and stamp >= 2400 * MS and row.quality & 1:
                            fault_outcomes['rt_a_valid_after_storage_error'] += 1
                for peer in peers:
                    if peer.source == index:
                        peer.publish(batch)
                outputs.extend(batch)
                for view in stim.capture(owner, batch):
                    domain, signal = stim.names[view.slot].rsplit('.', 2)[-2:]
                    if domain == 'CAN' and signal in can_signals:
                        bus = can_signals[signal]
                        original = view.input_origin
                        # Prove the native DBC result and timestamp after startup or hold.
                        expected = 2. if bus == 0 else 21.
                        assert original.bits == int.from_bytes(pack('<d', expected), 'little')
                        if original.source_ns > cadence:
                            rx_views[bus] += 1
                    outputs.append(view)
                for row in batch:
                    acquisition.publish(acquisition.incarnation, row.slot, row.source_ns, row, now_ns=stamp)
                for event in can.transfer(owner):
                    event_counts['ecu:' + event.state] += 1
            if stamp % window_ns == 0 or stamp == duration:
                flush(stamp)
            if stamp % (200 * MS) == 0:
                remote = call(telemetry.call, 'telemetry-poll')['observations']
                for identity in identities:
                    losses[identity] += remote[identity]['dropped']
                    if measurement is not None:
                        measured = call(measurement.call, 'measure', object_id=identity)
                        assert remote[identity]['samples'] == measured['samples']
                        deliveries[identity] += len(measured['samples'])
                        losses[identity] += measured['dropped']
                    else:
                        fault_outcomes['telemetry_delivered_without_measurement'] += len(remote[identity]['samples'])
                if faults and stamp == 1600 * MS:
                    measurement.__exit__()
                    measurement = None
                if faults and stamp == 2 * SECOND:
                    measurement, _ = call(connect, endpoint, credentials, 'reader')
                    owners.enter_context(measurement)
                    for key in identities:
                        call(measurement.call, 'subscribe', object_id=key, depth=64, interval_ns=20 * MS)
                    fault_outcomes['measurement_reconnected'] += 1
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
        capture_bus(restbus.advance(duration + settle_ns))
        if raw:
            flush(duration + settle_ns)
        recorded = writer.close()
        drain_ns = monotonic_ns() - shutdown
        session = open_session(recording)
        verified = readback(session, names.values(), raw_hash, signals)
        if faults:
            assert writer.failure.errno == ENOSPC and recorded['status'] == 'INCOMPLETE', recorded
            assert recorded['failed_windows'] and not recorded['dropped_windows'], recorded
            assert len(session.scan['complete']) == successful_before_fault and len(session.scan['open']) == 1
            assert not session.scan['missing'] and not session.scan['checksum_mismatch'] and not session.scan['orphan']
            assert all(fault_outcomes[label] > 0 for label in ('rt_b_invalid_while_partitioned', 'rt_b_valid_after_rejoin',
                        'rt_a_valid_after_storage_error', 'telemetry_delivered_without_measurement', 'measurement_reconnected'))
        else:
            assert not recorded.get('error'), recorded
            assert not any(items for category, items in session.scan.items() if category != 'complete')
        assert verified['all_raw_fields_match'] and verified['all_native_fields_match'], verified
        assert verified['native_rows'] == offered_rows - recorded['dropped_observations'] - recorded['failed_observations']
        assert verified['raw_rows'] == raw_count - recorded['dropped_raw'] - recorded['failed_raw']
        assert set(verified['dataset_revisions']) == {base.identity, tuned.identity}
        assert all(deliveries.values())
        if interval >= 750_000:
            assert set(rx_views) == set(native_rx) == {0, 1, 2, 3}
        for dataset in (base, tuned):
            assert Dataset.load(project.catalog, canonical_bytes(session.dataset(dataset.identity)),
                                dataset.identity) == dataset
        trigger = session.manifest['retention']['events']['authored-q4']
        if duration >= trigger_at + WINDOW_NS:
            assert recorded['status'] == 'COMPLETE' and trigger['status'] == 'AVAILABLE', recorded
            assert trigger['available_from_ns'] <= trigger_at - WINDOW_NS
            assert trigger['available_through_ns'] == trigger_at + WINDOW_NS
            assert not recorded['retention']['evicted_segments']
            pinned = [segment for segment in session.manifest['segments'] if segment['name'] in trigger['segments']]
            assert [segment['name'] for segment in pinned] == trigger['segments']
            assert pinned[0]['start_ns'] <= trigger['start_ns'] < trigger_at < trigger['end_ns'] <= pinned[-1]['end_ns']
            assert all(right['start_ns'] <= left['end_ns'] + cadence for left, right in zip(pinned, pinned[1:]))
            assert session.status == 'COMPLETE'
        return {'source': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                'profile': 'Q4', 'mode': mode, 'fault_outcomes': fault_outcomes, 'logical_ns': duration, 'wall_ns': wall_ns,
                'owner_cadence_ns': cadence, 'extra_native_outputs': extra_outputs,
                'authored_logging_selection_count': len(project.logging['selections']), 'native_rx_delivered': native_rx, 'native_rx_views_verified': rx_views,
                'observations_writer_admitted': committed_rows, 'native_task_samples': task_samples,
                'native_task_commits': task_commits, 'native_samples_processed': sum(task_samples.values()),
                'expired_restbus_by_cause': expiry_reasons, 'independently_scanned_segments': len(session.scan['complete']),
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
    parser.add_argument('--duration-s', type=int, default=8, choices=range(3, 126), metavar='3..125')
    parser.add_argument('--interval-us', type=int, default=4000, choices=range(100, 20001), metavar='100..20000')
    parser.add_argument('--cadence-us', type=int, default=20_000,
                        choices=(500, 1000, 2000, 4000, 5000, 10000, 20000))
    parser.add_argument('--extra-outputs', type=int, default=0, choices=range(31), metavar='0..30')
    parser.add_argument('--faults', action='store_true', help='Inject partition, reconnect and writer exhaustion')
    parser.add_argument('--mode', choices=('logical', 'paced'), default='paced')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    report = run(args.out, args.duration_s * SECOND, args.interval_us * 1000, args.mode, args.cadence_us * 1000, args.extra_outputs, args.faults)
    (args.out / 'report.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
