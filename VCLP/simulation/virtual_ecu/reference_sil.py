"""Deterministic four-application host loop over native commits and wire frames."""
import argparse
import asyncio
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack
from threading import Event
from uuid import UUID

from contracts.wire.format import HEADER, Header, PacketType
from core.can.dbc_tx import compile_tx
from core.catalog.catalog import Catalog
from core.datasets.revision import Dataset
from core.diagnostics.core_samples import core_samples
from core.diagnostics.events import CoreEvent
from core.diagnostics.profiles import logging_plan
from core.stimulation.selection import Selection
from core.wire.codec import Receiver, Session, encode
from engineering.common.session import EngineeringSession
from engineering.network.client import RemoteError
from engineering.sysinspect.download import download
from engineering.ui.chart_analysis import range_statistics
from engineering.sysinspect.session_recording import SessionRecording
from engineering.ui.time_window import TimeWindow
from services.calibration.journal import CalibrationEvents, FileJournal
from services.calibration.local import LocalCalibration
from services.capture.raw import RawFrame
from services.mdf.committed import InputOrigin
from services.mdf.native_segments import persist
from services.mdf.segment_writer import SegmentWriter, Window
from services.measurement.acquisition import AcquisitionManager
from services.session.transfer import transfer
from services.storage.retention import RetentionProfile, RetentionRequest
from services.telemetry.profiles import Profiles
from simulation.transports.network import NetworkProfile
from simulation.transports.virtual_can import BusProfile, VirtualCan
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.reference_deployment import ReferencePackage
from simulation.virtual_ecu.reference_native import NativeVehicle, open_native
from simulation.virtual_ecu.reference_network import ReferenceControls, connect, deploy, remote_engineering, stage_bundle
from simulation.virtual_ecu.reference_telemetry import ReferenceRelays, observation_json, pump_relays


MS = 1_000_000
STOP = 450 * MS
SECOND = 1000 * MS
TRIGGER_NS = 60 * SECOND
GENERATION = 1
PROFILE = {'bytes': 64*1024*1024, 'bytes_per_second': 512*1024, 'event_slots': 2}


def authorized(actor, action, _):
    return actor == 'operator' or action.lower() in {'open', 'read', 'status', 'subscribe'}


class Peer:
    """One ICD-04 EXT stream per declared remote reference dependency."""
    def __init__(self, source, destination, model, native):
        self.source, self.destination = source, destination
        self.model, self.native = model, native
        self.slot = source['output_slot']
        self.src, self.dst = source['node'], destination['node']
        self.types = {self.slot: 10}
        self.epoch = 0
        self.generation = GENERATION
        self.disconnected = False
        self.reset = True
        self.session = None
        self.rejected = self.sequence_gaps = 0

    def send(self, row):
        if self.disconnected:
            return
        if row.generation != self.generation:
            raise RuntimeError('Publication outside peer deployment admission')
        if self.reset and (self.session is None or self.session.epoch != self.epoch):
            short_boot = int(row.boot.hex()[-16:], 16)
            self.session = Session(row.node, self.destination['node'], 1 + row.core, self.generation,
                                   short_boot, self.epoch)
            self.receiver = Receiver()
            self.receiver.install_snapshot(self.session, (row.commit - 1) & 0xffffffff)
        header = Header(PacketType.EXT, 0, self.session.source, self.session.destination, self.session.stream,
                        self.generation, self.session.boot, row.commit, self.epoch, row.source_ns, 1)
        payload = encode(header, [(self.slot, row.quality, 10, 0, row.bits)], self.types)
        self.model.send(self.src, self.dst, payload, 100_000)

    def deliver(self, packet):
        if self.disconnected or packet['outcome'] != 'delivered':
            return
        if self.session is None or self.session.epoch != self.epoch:
            return
        wire = bytes.fromhex(packet['payload_hex'])
        fields = HEADER.unpack_from(wire)
        if (fields[8], fields[11]) != (self.generation, self.epoch):
            return
        try:
            header, records, lost = self.receiver.accept(wire, self.types)
        except ValueError:
            self.rejected += 1
            return
        self.sequence_gaps += lost
        _, quality, _, delta, bits = records[0]
        if lost:
            quality = (quality & ~1) | 4
        if self.reset:
            quality |= 16
            self.reset = False
        self.native.expect(f"peer {self.destination['user_core']} {header.sequence} {header.epoch} "
                           f"{header.base_time_ns + delta} {quality} {bits} {self.generation}", 'mirrored')

    def transition(self, up, now):
        self.disconnected = not up
        self.epoch += 1
        self.reset = True
        self.native.expect(f"peer-bind {self.destination['user_core']} {self.generation} {self.epoch} {now}",
                           'mirrored')


class Capture:
    """Reuse the default bounded Python writer with a declared trigger profile."""
    def __init__(self, path, catalog, plans, dataset, boot, seed, deployment, journal, *, full_window):
        self.writer = SegmentWriter(path, {app['output_slot']:
            catalog.resolve(catalog.handle(app['outputs'][0]))['name'] for app in plans}, catalog=catalog,
            datasets=(dataset,), activation_events=True, core_depth=2,
            session_context={'boot': boot, 'started_ns': 0, 'catalog_generation': GENERATION,
                             'reference_seed': seed, 'deployment': deployment,
                             'user_period_ns': SECOND if full_window else None,
                             'raw_scope': 'initial-fault-window-and-first-10-ms-per-second'
                             if full_window else 'all-admitted-frames'},
            retention_profile=RetentionProfile.admit(
                dict(PROFILE, bytes=128*1024*1024) if full_window else PROFILE, path.parent))
        self.journal = journal
        self.encoder = CalibrationEvents(UUID(hex=boot), UUID(int=801), UUID(int=802),
                                         generation=1, domain=10, node=1, core=0)
        self.rows, self.raw, self.audit = [], [], []
        self.writer.submit(Window(events=(self.encoder.checkpoint(0, dataset.identity),), end_ns=0))
        if not full_window:
            self.trigger(0)

    def trigger(self, now):
        self.writer.request_retention(RetentionRequest('trigger', 'reference-drive', now))

    def __enter__(self):
        return self

    def __exit__(self, error_type, error, _):
        if self.writer.closed:
            return
        if error is not None:
            self.writer.fail_input(error)
        self.close()

    def close(self):
        self.report = self.writer.close()
        return self.report

    def __call__(self, transition):
        self.journal(transition)
        if transition.phase in {'ACTIVATE', 'COMMIT', 'RECONCILE'}:
            self.audit.extend(self.encoder.transition(transition))

    def recovered_requests(self):
        return self.journal.recovered_requests()

    def flush(self, now):
        if self.rows or self.raw:
            self.writer.submit(Window(tuple(self.rows), tuple(self.raw), end_ns=now))
            self.rows.clear()
            self.raw.clear()

    def calibration(self, session, plan, active, native, now):
        identity = UUID(int=300)
        session.stage_scalar(identity, active.identity, plan['gain'], 1.5, now)
        session.prepare(identity, now)
        self.activate(session, identity, native, now)

    def activate(self, session, identity, native, now):
        candidate = session._own(identity, 'activate').target
        self.journal.admit_activation()
        self.writer.reserve_calibration(candidate)
        self.flush(now)
        try:
            session.activate_at_boundary(identity, now)
        finally:
            self.writer.finish_calibration(Window(events=tuple(self.audit), end_ns=now) if self.audit else None)
            self.audit.clear()
        if native.revision() != candidate.identity or session.outcome(identity) != 'APPLIED':
            raise RuntimeError('Reference group calibration could not be verified')


def sensor_values(now, seed):
    # Deterministic test stimuli, not a physical vehicle plant.
    tick = now // MS
    wheel = 12 + tick // 10 if tick < 200 else max(4, 32 - (tick - 200) // 8)
    return (5 + seed % 3 + tick // 100, wheel, 304 + tick // 10, 400 - tick // 25)


class DownloadClient:
    def __init__(self, root, writer=None, after_first_read=None):
        self.root, self.writer = root, writer
        self.snapshot = {}
        self.after_first_read = after_first_read

    def call(self, cmd, **fields):
        if not authorized('reader', 'read', 'recording'):
            raise PermissionError('Reference recording read denied')
        result = transfer(self.root, cmd, fields, self.snapshot, active_writer=self.writer)
        if cmd == 'session-read' and self.after_first_read:
            callback, self.after_first_read = self.after_first_read, None
            callback()
        return result


def simulate(build, root, seed, *, multicast=False, full_window=False, network=False, selective=False,
             network_faults=False):
    if selective and not (network and full_window):
        raise ValueError('Selective qualification requires the connected full-window profile')
    design = json.loads((build / 'reference.profile.json').read_text())
    plans = design['apps']
    if not design['admission']['admitted']:
        raise ValueError('Reference resource budget rejected')
    catalog = Catalog.load((build / 'reference.catalog.json').read_bytes(), GENERATION)
    package = ReferencePackage(build, design, record_period_ns=SECOND if full_window else None)
    raw = (build / 'reference.dataset.json').read_bytes()
    dataset = Dataset.load(catalog, raw, sha256(raw).hexdigest())
    model = VirtualECU(seed)
    model.boot()
    boots = [model.nodes[i].boot_id for i in (1, 2)]
    profile = (NetworkProfile(depth=8, jitter_ns=25*MS, loss_ppm=200_000, duplicate_ppm=500_000)
               if network_faults else NetworkProfile(depth=4, jitter_ns=50_000))
    for src, dst in ((1, 2), (2, 1)):
        model.configure_network(src, dst, profile)
    plant_tx = [compile_tx((Path(__file__).parents[2] / f'projects/reference_vehicle/bus{i}.dbc').read_text(),
                           plan['owner'] + 'Plant') for i, plan in enumerate(plans)]
    owners = {(i, plan['tx_id'], False): plan['owner'] for i, plan in enumerate(plans)}
    owners.update({(i, plan['rx_id'], False): f'plant-{i}' for i, plan in enumerate(plans)})
    can = VirtualCan(seed, [BusProfile(1_000_000, 4_000_000, 4)] * 4, owners)
    for plan in plans:
        can.bind_generation(plan['owner'], GENERATION)
    can.schedule_bus_state(1, 140*MS, off=True)
    can.schedule_bus_state(1, 180*MS, off=False)
    model.schedule_fault(210*MS, 2, 'link_down', peer=1)
    model.schedule_fault(280*MS, 2, 'link_up', peer=1)
    trace, commits = [], []
    commit_counts, tx_counts = [0]*4, [0]*4
    active_download = {}
    remote_evidence = {}
    transitions = []
    stop = 2*TRIGGER_NS if full_window else STOP
    raw_seq = [0] * 4
    core_ids = {row['name']: UUID(row['uuid']) for row in logging_plan([])['system_core']['periodic']}
    with ExitStack() as owners:
        process = owners.enter_context(open_native(build))
        native = NativeVehicle(process, boots, plans)
        deployment = package.service(root / 'deployment', native, 'operator', authorized)
        recordings = root / 'recordings' if network else root
        recordings.mkdir(exist_ok=True)
        journal = FileJournal(root / 'calibration.jsonl')
        capture = None

        def start_recording(path):
            nonlocal capture
            capture = owners.enter_context(Capture(Path(path), catalog, plans, dataset, model.nodes[0].boot_id, seed,
                                                   deployment_status['active'], journal, full_window=full_window))
            return capture

        def journal_transition(transition):
            (capture if capture is not None else journal)(transition)

        journal_transition.recovered_requests = journal.recovered_requests
        sources = {app['outputs'][0]: app['output_slot'] for app in plans}
        acquisition = AcquisitionManager((model.nodes[0].boot_id, GENERATION), sources.values(), authorized)
        selections = [Selection() for _ in plans]
        if network:
            controls = ReferenceControls(acquisition, sources, start_recording, selections)
            loop, endpoint, credentials, network_service = owners.enter_context(
                remote_engineering(controls, root, model, deployment, catalog, GENERATION))

            def remotely(function, *args, **kwargs):
                return loop.run_until_complete(asyncio.to_thread(function, *args, **kwargs))

            deployment_status = remotely(deploy, endpoint, credentials, package)
        else:
            package.stage(deployment)
            deployment.session.validate_deployment(package.raw)
            deployment.session.activate_deployment(package.raw)
            deployment_status = deployment.session.deployment()
        calibration = LocalCalibration(catalog, dataset, native, authorize=authorized, journal=journal_transition)
        deployment.runtime.calibration_busy = lambda: calibration.pending is not None
        engineers = [EngineeringSession(role, calibration=calibration, authorize=authorized)
                     for role in ('operator', 'reader')]
        if network:
            controls.service = calibration
            operator, found = remotely(connect, endpoint, credentials, 'operator')
            owners.enter_context(operator)
            reader, _ = remotely(connect, endpoint, credentials, 'reader')
            owners.enter_context(reader)
            remote_evidence.update(sessions=network_service.clients, catalog=found['catalog_hash'],
                                   boot=found['boot'], deployment=remotely(operator.call, 'deploy-status'))
            if remotely(operator.call, 'catalog') != json.loads(catalog.export())['objects']:
                raise RuntimeError('Discovery and Engineering Catalog disagree')
            for client in (operator, reader):
                for object_id in sources:
                    remotely(client.call, 'subscribe', object_id=object_id, depth=2)
            remotely(operator.call, 'record-start', name='run')
        else:
            start_recording(recordings / 'run')
        if full_window:
            executor = owners.enter_context(ThreadPoolExecutor(max_workers=1))
            first_read, resume = Event(), Event()
            owners.callback(resume.set)

            def wait_during_transfer():
                first_read.set()
                if not resume.wait(30):
                    raise TimeoutError('Reference transfer did not see subsequent recording')

            def download_active():
                if network:
                    destination = root / 'active-download'
                    destination.mkdir()
                    interrupted, _ = connect(endpoint, credentials, 'reader')
                    reused = {'resumed_prefix_bytes': 0, 'resumed_complete_artifacts': 0}
                    with interrupted:
                        session, = interrupted.call('session-list')
                        if selective:
                            seen = set()

                            class InterruptedTransfer:
                                def call(self, command, **fields):
                                    if command == 'session-read':
                                        seen.add(fields['artifact'])
                                        if len(seen) == 3:
                                            interrupted.__exit__()
                                            raise ConnectionError('Disconnected after two verified artifacts')
                                    return interrupted.call(command, **fields)

                            try:
                                download(InterruptedTransfer(), session, destination)
                            except ConnectionError:
                                reused['resumed_complete_artifacts'] = len(list(destination.glob('segment_*.mf4')))
                                if reused['resumed_complete_artifacts'] != 2:
                                    raise RuntimeError('Reference interruption missed its artifact boundary')
                        else:
                            query = {'name': session['name'], 'identity': session['identity']}
                            files = interrupted.call('session-files', **query, active=True)
                            first = next(file for file in files if file['name'].endswith('.mf4'))
                            data = interrupted.call('session-read', **query, artifact=first['name'],
                                                    sha256=first['sha256'], offset=0)
                            partial = destination / f".{first['name']}.{first['sha256']}.partial"
                            partial.write_bytes(b64decode(data, validate=True)[:12])
                            reused['resumed_prefix_bytes'] = 12
                    client, _ = connect(endpoint, credentials, 'reader')
                    completed = {path.name for path in destination.glob('segment_*.mf4')}
                    with client:
                        class GatedTransfer:
                            def call(self, command, **fields):
                                if command == 'session-read' and fields['artifact'] in completed:
                                    raise RuntimeError('Reference transfer downloaded an already verified artifact')
                                reply = client.call(command, **fields)
                                if command == 'session-read' and not first_read.is_set():
                                    wait_during_transfer()
                                return reply
                        session, = client.call('session-list')
                        download(GatedTransfer(), session, destination)
                    return reused
                else:
                    client = DownloadClient(recordings, capture.writer, wait_during_transfer)
                    session, = client.call('session-list')
                    download(client, session, root / 'active-download')
        measurement = [acquisition.open(eng.principal, expires_ns=stop + SECOND, now_ns=0) for eng in engineers]
        for token in measurement:
            acquisition.subscribe_many(token, ((slot, 0, 4) for slot in sources.values()))
        now = 0
        if multicast:
            relays = ReferenceRelays(owners, acquisition, sources, plans, boots, catalog.sha256,
                                     lambda: now, selective=selective)
        else:
            relay = Profiles(acquisition, sources)
            telemetry = acquisition.open('reader', expires_ns=stop + SECOND, now_ns=0)
            relay.attach(telemetry, list(sources), 0)
        peers = [Peer(plans[app['peer_core']], app, model, native) for app in plans if app['peer']]
        generations = [GENERATION]*4
        if selective:
            for variant, manifest in package.bundles.items():
                if variant:
                    remotely(stage_bundle, operator, package, manifest.decode())
                digest = sha256(manifest).hexdigest()
                if capture.writer.artifact_bytes + len(manifest) > capture.writer.artifact_budget:
                    raise ValueError('Reference deployment artifacts exceed recording admission')
                persist(capture.writer.root / f'deployment-{digest}.json', manifest)
                capture.writer.artifact_bytes += len(manifest)
        cursor = len(model.trace)
        installed = [None] * 4
        core_seq = 0
        if selective:
            deployment.runtime.logical_time = lambda: now

        schedule = {
            29*SECOND: ('activate', 3, 'INVALID_REQUEST'),
            30*SECOND: ('activate', 1, None),
            40*SECOND: ('rollback', 0, None),
            45*SECOND: ('activate', 2, 'SERVICE_STATE'),
            46*SECOND: ('recover', 0, None),
            TRIGGER_NS + SECOND + 500*MS: ('verify-interrupted', 1, 'SERVICE_STATE'),
            TRIGGER_NS + SECOND + 510*MS: ('verify', 1, None),
            TRIGGER_NS + 3*SECOND: ('rollback', 0, None),
        }

        def selective_boundary(now):
            nonlocal core_seq
            operation, variant, expected_error = schedule[now]
            manifest = package.bundles[variant]
            method = 'activate' if operation == 'verify-interrupted' else operation
            status = deployment.session.deployment()
            capture.flush(now)
            verify = deployment.runtime.verify
            if operation == 'verify-interrupted':
                # Withhold the first readback after a real activation. A later
                # explicit Verify has to obtain independent native readback.
                deployment.runtime.verify = lambda _: False
            try:
                remotely(operator.call, f'deploy-{method}', manifest=manifest.decode(),
                         expected_generation=status['active_generation'])
            except RemoteError as error:
                if error.code != expected_error:
                    raise
            else:
                if expected_error is not None:
                    raise RuntimeError('Reference deployment unexpectedly succeeded')
            finally:
                deployment.runtime.verify = verify
            actual, apps = native.applications()
            if actual != generations[0]:
                generations[0] = actual
                for event in can.bind_generation(plans[0]['owner'], actual):
                    bus_event(event)
                acquisition.invalidate_source(plans[0]['output_slot'])
                if multicast:
                    relays.replace_dynamics(actual)
                for peer in peers:
                    if peer.source is plans[0]:
                        peer.generation = actual
                        peer.transition(not peer.disconnected, now)
            digest = sha256(manifest).hexdigest()
            snapshot = remotely(operator.call, 'deploy-status')
            live_state = native.dynamics_state()
            transitions.append({'time_ns': now, 'operation': operation, 'variant': variant,
                                'manifest_sha256': digest, 'deployment': snapshot, 'apps': apps,
                                'commit_counts': commit_counts.copy(), 'state': live_state,
                                'checkpoint': deployment.runtime.last_state, 'error': expected_error,
                                'dataset': native.revision()})
            core_seq += 1
            phases = {'activate': 1, 'verify-interrupted': 2, 'verify': 2, 'rollback': 3, 'recover': 4}
            outcome = 1 if expected_error == 'INVALID_REQUEST' else 2 if expected_error else 0
            event = CoreEvent(1, 14, 5, actual, 0, now, core_seq, UUID(hex=boots[0]), 10, 1, 0, 1, now,
                              UUID(int=900 + core_seq), bytes.fromhex(digest), phases[operation], outcome,
                              UUID('d60c925b-9500-51c9-a77b-a96f727d3489'))
            if not capture.writer.submit(Window(events=((now, event),), end_ns=now)):
                raise RuntimeError('Reference deployment event was not admitted')

        def core_window(now):
            providers = {}
            for lane, diag in enumerate(can.diagnostics()):
                providers[f'System.Can.{lane}.Tx'] = (tx_counts[lane], now)
                misses = native.request(f'diagnostics {lane}').split()[-1]
                providers[f'System.Core.{lane}.DeadlineMiss'] = (int(misses), now)
                providers[f'System.Can.{lane}.Drops'] = (diag['outcomes'].get('DROPPED', 0), now)
                providers[f'System.Can.{lane}.State'] = (3 if diag['off'] else 1, now)
            if network:
                controls.providers = providers
            capture.writer.submit(Window(core=tuple(core_samples(providers, now)), end_ns=now))

        def bus_event(event):
            nonlocal core_seq
            if not full_window or event.time_ns <= STOP:
                trace.append(asdict(event))
            req, bus = event.request, event.bus
            if event.state in {'BUS_OFF_ENTER', 'RECOVERED'}:
                off = event.state == 'BUS_OFF_ENTER'
                native.expect(f'bus {bus} {int(off)}', 'state')
                capture.flush(event.time_ns)
                old, new = (1, 3) if off else (3, 1)
                core_seq += 1
                item = CoreEvent(1, 6, 1, GENERATION, 0, event.time_ns, core_seq,
                                 UUID(hex=boots[bus//2]), 10, plans[bus]['node'], bus, 1, event.time_ns,
                                 core_ids[f"System.Can.{bus}.State"], bytes(32), old, new, UUID(int=890+bus))
                capture.writer.submit(Window(events=((event.time_ns, item),), end_ns=event.time_ns))
            if event.state != 'SENT':
                return
            tx = req.application_request_id is not None
            tx_counts[bus] += tx
            if not tx and event.rx != 'RX_DELIVERED':
                return
            frame = req.frame
            raw_seq[bus] += 1
            invalid = (bus == 2 and 285*MS <= event.time_ns < 315*MS and not tx)
            quality = 0 if invalid else 1
            if not tx:
                native.expect(f'rx {bus} {raw_seq[bus]} {event.started_ns} {event.time_ns} {quality} '
                              f'{frame.payload.hex()}', 'rx 0')
            if full_window and event.time_ns > STOP and event.time_ns % SECOND >= 10*MS:
                return
            capture.raw.append(RawFrame(boots[bus//2], bus, raw_seq[bus], 0, event.started_ns, event.time_ns,
                                        quality, frame.payload, frame.fd, frame.brs, frame.identifier, frame.dlc,
                                        frame.extended, tx, req.application_request_id or 0))

        for now in range(0, stop + 1, 5*MS):
            if network:
                controls.tick = now
            for event in can.advance(now):
                bus_event(event)
            model.run_until(now)
            for entry in model.trace[cursor:]:
                if entry['kind'] in {'link_down', 'link_up'}:
                    for peer in peers:
                        if (peer.src, peer.dst) == (entry['node'], entry['peer']):
                            peer.transition(entry['kind'] == 'link_up', now)
                elif entry['kind'] == 'packet':
                    for peer in peers:
                        if (peer.src, peer.dst) == (entry['source'], entry['destination']):
                            peer.deliver(entry)
            if full_window and now > STOP:
                del model.trace[cursor:]
            cursor = len(model.trace)
            if selective and now in schedule:
                selective_boundary(now)
            if now == 200*MS:
                if network:
                    tx = str(UUID(int=300))
                    fields = {'tx': tx, 'base': calibration.active.identity, 'object': plans[0]['gain'], 'value': 1.5}
                    try:
                        remotely(reader.call, 'scalar', **fields)
                    except RemoteError as error:
                        if error.code != 'ACCESS_DENIED':
                            raise
                        remote_evidence['reader_write'] = error.code
                    else:
                        raise RuntimeError('Read-only client staged an edit')
                    remotely(operator.call, 'scalar', **fields)
                    remotely(operator.call, 'prepare', tx=tx)
                    remote_evidence['activation'] = remotely(operator.call, 'activate', tx=tx)
                else:
                    capture.calibration(engineers[0], plans[0], calibration.active, native, now)
            if now == 220*MS:
                engineers[0]._check('stimulate', plans[0]['inputs'][0])
                for lane, value in ((0, 10.0), (3, 360.0)):
                    selections[lane].enable(engineers[0], now, 10, 60*MS, [[0, value]])
            if now % (10*MS) == 0:
                stimulus_time = now if now <= STOP else now % (400*MS)
                for i, value in enumerate(sensor_values(stimulus_time, seed)):
                    field = plant_tx[i].fields[0].name
                    result = can.submit(i, f'plant-{i}', plant_tx[i].encode({field: value}), now, now + 5*MS)
                    if not full_window or now <= STOP:
                        trace.append(asdict(result))
            for i, plan in enumerate(plans):
                if now % plan['period_ns']:
                    continue
                chosen = selections[i].select(now)
                if installed[i] != chosen:
                    native.expect(f'stim {i} ' + ' '.join(map(str, chosen or (0, 0, 0, 0))), 'stimulation')
                    installed[i] = chosen
                row, tx = native.step(i, now, deadline_met=(i, now) != (0, 190*MS))
                if tx:
                    if tx.bus != i or tx.accepted_ns != now or tx.generation != generations[i]:
                        raise RuntimeError('Native CAN request outside its deployment and release')
                    result = can.submit(tx.bus, plan['owner'], tx.frame, tx.earliest_ns, tx.deadline_ns,
                                        priority=tx.priority, application_request_id=tx.request_id,
                                        generation=tx.generation)
                    if not full_window or now <= STOP:
                        trace.append(asdict(result))
                if row is None:
                    continue
                commit_counts[i] += 1
                for peer in peers:
                    if peer.source is plan:
                        peer.send(row)
                # The admitted endurance profile records four actual publications at 1 Hz.
                if full_window and now % SECOND:
                    continue
                source = native.request(f'input {i}').split()
                if len(source) != 7 or source[0] != 'input':
                    raise RuntimeError('Original input evidence unavailable')
                row = replace(row, input_origin=InputOrigin(*map(int, source[1:4]), chosen[0] if chosen else 0,
                                                           *map(int, source[4:])))
                capture.rows.append(row)
                acquisition.publish((model.nodes[0].boot_id, GENERATION), row.slot, row.source_ns, row, now_ns=now)
                commits.append({'core': i, 'release': row.release, 'commit': row.commit, 'time_ns': now,
                                'value': unpack('<d', row.bits.to_bytes(8, 'little'))[0],
                                'quality': row.quality, 'revision': row.parameter_revision.hex(),
                                'original': asdict(row.input_origin), 'requested_id': tx.request_id if tx else None})
                if full_window:
                    commits[-1].update(source_ns=row.source_ns, seq=row.source_seq, boot=row.boot.hex(),
                                       node=row.node, task=row.task, epoch=row.epoch,
                                       generation=row.generation, domain=row.domain)
            relayed = pump_relays(relays.streams) if multicast else relay.poll(telemetry, now)['observations']
            for slot_id, slot in sources.items():
                samples = relayed[slot_id]['samples']
                for token in measurement:
                    local, lost = acquisition.drain(token, slot, now_ns=now)
                    measured = [observation_json(row) if multicast else row for _, row in local]
                    if lost or relayed[slot_id]['dropped'] or measured != samples:
                        raise RuntimeError('Reference Engineering clients disagree on committed data')
            if full_window and 0 < now <= STOP and now % (80*MS) == 0:
                capture.flush(now)
            if network and now in (0, 59*SECOND, 62*SECOND):
                network_service.frames = sum(commit_counts)
                measured = [{key: remotely(client.call, 'measure', object_id=key) for key in sources}
                            for client in (operator, reader)]
                if measured[0] != measured[1]:
                    raise RuntimeError('Independent remote measurement results disagree')
                if now == 62*SECOND:
                    remote_evidence['status_during_recording'] = remotely(reader.call, 'system-status')
                remote_evidence.setdefault('measurements', {})[str(now)] = {
                    'samples': sum(len(row['samples']) for row in measured[0].values()),
                    'dropped': sum(row['dropped'] for row in measured[0].values()),
                }
            if now % (SECOND if full_window else 80*MS) == 0:
                capture.flush(now)
                if full_window:
                    core_window(now)
                # Functional SIL advances the driver clock after the storage
                # boundary, outside native execution. Keep the short and
                # endurance profiles independent of filesystem scheduling.
                capture.writer.queue.join()
                if full_window:
                    if now == TRIGGER_NS:
                        capture.trigger(now)
                    if now == TRIGGER_NS + SECOND:
                        pending = executor.submit(download_active)
                        ready = remotely(first_read.wait, 30) if network else first_read.wait(30)
                        if not ready:
                            if pending.done():
                                pending.result()
                            raise TimeoutError('Reference active download did not start')
                        active_download['commits_at_first_read'] = commit_counts.copy()
                    if now == TRIGGER_NS + 2*SECOND:
                        active_download['commits_before_release'] = commit_counts.copy()
                        active_download['recorded_through_before_release'] = capture.writer.retention.status[
                            'confirmed_through_ns']
                        resume.set()
                        if network:
                            active_download.update(remotely(pending.result, 30))
                            with capture.writer.retention.reader_lock:
                                active_download['reader_leases_after_transfer'] = len(capture.writer.retention.readers)
                            if selective:
                                session, = remotely(reader.call, 'session-list')
                                try:
                                    remotely(download, reader, session, root / 'active-download')
                                except ValueError as error:
                                    if 'snapshot changed' not in str(error):
                                        raise
                                    active_download['changed_snapshot_rejected'] = True
                                else:
                                    raise RuntimeError('A changed active snapshot overwrote the earlier download')
                        else:
                            pending.result(timeout=30)

        for event in can.advance(stop + MS):
            bus_event(event)
        names = ('accepted', 'bus_off', 'expired', 'queue_full', 'invalid', 'denied', 'stale',
                 'peak', 'deadline_misses')
        counters = [dict(zip(names, map(int, native.request(f'diagnostics {i}').split()[1:]), strict=True))
                    for i in range(4)]
        capture.flush(stop + MS)
        core_window(stop + MS)
        if network:
            controls.tick = stop + MS
            remote_evidence['stop'] = remotely(operator.call, 'record-stop')['status']
        final_revision = native.revision()
        process.stdin.write('quit\n')
        process.stdin.flush()
        if process.wait(timeout=5):
            raise RuntimeError('Reference applications did not shut down cleanly')
    return {'seed': seed, 'catalog': catalog.sha256, 'initial_revision': dataset.identity,
            'final_revision': final_revision, 'admission': design['admission'], 'commits': commits,
            'deployment': {key: value for key, value in deployment_status.items()
                           if network or key != 'active_incarnation'},
            'native_tx_diagnostics': counters,
            'virtual_can': can.diagnostics(), 'wire': model.trace, 'can': trace,
            **({'peer_network_faults': [{'source': peer.src, 'destination': peer.dst,
                                        'rejected': peer.rejected, 'missing_sequences': peer.sequence_gaps}
                                       for peer in peers]} if network_faults else {}),
            **({'selective_transitions': transitions} if selective else {}),
            **({'remote': remote_evidence} if network else {}),
            **({'commit_counts': commit_counts, 'active_download': active_download,
                'package': json.loads(package.raw),
                'retention': {key: capture.report['retention'][key] for key in
                              ('retained_bytes', 'retained_segments', 'evicted_segments', 'artifact_bytes')},
                'capture_queue_peak': capture.report['observed_queue_peak']} if full_window else {}),
            'capture': {key: capture.report[key] for key in ('status', 'segments', 'bytes_committed', 'dropped_windows',
                                                             'dropped_raw', 'dropped_core', 'dropped_observations')}}


def run(build, root, seed, *, multicast=False, full_window=False, network=False, selective=False,
        network_faults=False):
    root.mkdir(exist_ok=True, parents=True)
    result = simulate(build, root, seed, multicast=multicast, full_window=full_window, network=network,
                      selective=selective, network_faults=network_faults)
    if any(value for key, value in result['capture'].items() if key.startswith('dropped_')):
        raise RuntimeError(f"Unadmitted loss in the reference recorder: {result['capture']}")
    client = DownloadClient(root / 'recordings' if network else root)
    session, = (item for item in client.call('session-list') if item['name'] == 'run')
    download(client, session, root / 'download')
    record = SessionRecording(root / 'download')
    result['historical_revisions'] = sorted({item[-2] for item in record.dataset_revisions()})
    selected = {channel.name: channel for channel in record.parts
                if channel.name.rsplit('.', 1)[-1] in {'Sideslip', 'TorqueLimit', 'CoolingRequest', 'PowerLimit'}}
    if selective:
        selected = {f'{channel.name} [generation {channel.context[0][4]}]': channel for channel in record.parts
                    if channel.name in selected}
    window = TimeWindow(0, 2*TRIGGER_NS + 1 if full_window else 1)
    series = {name: (sample for sample, _ in record.observations(channel, window))
              for name, channel in selected.items()}
    stats = range_statistics(series, window.lower, window.upper)
    result['sysinspect'] = {name: {key: row[key] for key in ('count', 'missing', 'minimum', 'maximum')}
                            for name, row in stats.items()}
    result['trigger'] = record.session.metadata['retention']['events']['reference-drive']['status']
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', type=Path, default=Path('build/host'))
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--multicast', action='store_true')
    parser.add_argument('--full-window', action='store_true')
    parser.add_argument('--network', action='store_true')
    parser.add_argument('--selective', action='store_true')
    parser.add_argument('--network-faults', action='store_true')
    args = parser.parse_args()
    print(json.dumps(run(args.build, args.root, args.seed, multicast=args.multicast, full_window=args.full_window,
                         network=args.network, selective=args.selective, network_faults=args.network_faults),
                     indent=2, default=lambda raw: raw.hex()))


if __name__ == '__main__':
    main()
