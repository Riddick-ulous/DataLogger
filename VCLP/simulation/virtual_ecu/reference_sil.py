"""Deterministic four-application host loop over native commits and wire frames."""
import argparse
from contextlib import ExitStack
from dataclasses import asdict, replace
from hashlib import sha256
import json
from pathlib import Path
from struct import unpack
from uuid import UUID

from contracts.wire.format import Header, PacketType
from core.can.dbc_tx import compile_tx
from core.catalog.catalog import Catalog
from core.datasets.revision import Dataset
from core.diagnostics.core_samples import core_samples
from core.diagnostics.events import CoreEvent
from core.diagnostics.profiles import logging_plan
from core.stimulation.selection import Selection
from core.wire.codec import Receiver, Session, encode
from engineering.common.session import EngineeringSession
from engineering.sysinspect.download import download
from engineering.ui.chart_analysis import range_statistics
from engineering.sysinspect.session_recording import SessionRecording
from engineering.ui.time_window import TimeWindow
from services.calibration.journal import CalibrationEvents, FileJournal
from services.calibration.local import LocalCalibration
from services.capture.raw import RawFrame
from services.mdf.committed import InputOrigin
from services.mdf.segment_writer import SegmentWriter, Window
from services.measurement.acquisition import AcquisitionManager
from services.session.transfer import transfer
from services.storage.retention import RetentionProfile, RetentionRequest
from services.telemetry.profiles import Profiles
from simulation.transports.network import NetworkProfile
from simulation.transports.virtual_can import BusProfile, VirtualCan
from simulation.virtual_ecu.model import VirtualECU
from simulation.virtual_ecu.reference_native import NativeVehicle, open_native
from simulation.virtual_ecu.reference_telemetry import observation_json, pump_relays, start_relays


MS = 1_000_000
STOP = 450 * MS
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
        self.src, self.dst = source['node'] - 1, destination['node'] - 1
        self.types = {self.slot: 10}
        self.epoch = 0
        self.disconnected = False
        self.reset = True
        self.session = None

    def send(self, row):
        if self.disconnected:
            return
        if self.reset and (self.session is None or self.session.epoch != self.epoch):
            short_boot = int(row.boot.hex()[-16:], 16)
            self.session = Session(row.node, self.destination['node'], 1 + row.core, GENERATION,
                                   short_boot, self.epoch)
            self.receiver = Receiver()
            self.receiver.install_snapshot(self.session, (row.commit - 1) & 0xffffffff)
        header = Header(PacketType.EXT, 0, self.session.source, self.session.destination, self.session.stream,
                        GENERATION, self.session.boot, row.commit, self.epoch, row.source_ns, 1)
        payload = encode(header, [(self.slot, row.quality, 10, 0, row.bits)], self.types)
        self.model.send(self.src, self.dst, payload, 100_000)

    def deliver(self, packet):
        if self.disconnected or packet['outcome'] != 'delivered':
            return
        header, records, lost = self.receiver.accept(bytes.fromhex(packet['payload_hex']), self.types)
        _, quality, _, delta, bits = records[0]
        if lost:
            quality = (quality & ~1) | 4
        if self.reset:
            quality |= 16
            self.reset = False
        self.native.expect(f"peer {self.destination['user_core']} {header.sequence} {header.epoch} "
                           f"{header.base_time_ns + delta} {quality} {bits}", 'mirrored')

    def transition(self, up, now):
        self.disconnected = not up
        self.epoch += 1
        self.reset = True
        self.native.expect(f"peer {self.destination['user_core']} 0 {self.epoch} {now} 16 0", 'mirrored')


class Capture:
    """Reuse the default bounded Python writer with a declared trigger profile."""
    def __init__(self, root, catalog, plans, dataset, boot, seed):
        self.writer = SegmentWriter(root / 'run', {app['output_slot']:
            catalog.resolve(catalog.handle(app['outputs'][0]))['name'] for app in plans}, catalog=catalog,
            datasets=(dataset,), activation_events=True, core_depth=2,
            session_context={'boot': boot, 'started_ns': 0, 'catalog_generation': GENERATION,
                             'reference_seed': seed},
            retention_profile=RetentionProfile.admit(PROFILE, root))
        self.journal = FileJournal(root / 'calibration.jsonl')
        self.encoder = CalibrationEvents(UUID(hex=boot), UUID(int=801), UUID(int=802),
                                         generation=1, domain=10, node=1, core=0)
        self.rows, self.raw, self.audit = [], [], []
        self.writer.submit(Window(events=(self.encoder.checkpoint(0, dataset.identity),), end_ns=0))
        self.writer.request_retention(RetentionRequest('trigger', 'reference-drive', 0))

    def __enter__(self):
        return self

    def __exit__(self, error_type, error, _):
        if error is not None:
            self.writer.fail_input(error)
        self.report = self.writer.close()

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


def simulate(build, root, seed, *, multicast=False):
    design = json.loads((build / 'reference.profile.json').read_text())
    plans = design['apps']
    if not design['admission']['admitted']:
        raise ValueError('Reference resource budget rejected')
    catalog = Catalog.load((build / 'reference.catalog.json').read_bytes(), GENERATION)
    raw = (build / 'reference.dataset.json').read_bytes()
    dataset = Dataset.load(catalog, raw, sha256(raw).hexdigest())
    model = VirtualECU(seed)
    model.boot()
    boots = [model.nodes[i].boot_id for i in (0, 1)]
    for src, dst in ((0, 1), (1, 0)):
        model.configure_network(src, dst, NetworkProfile(depth=4, jitter_ns=50_000))
    plant_tx = [compile_tx((Path(__file__).parents[2] / f'projects/reference_vehicle/bus{i}.dbc').read_text(),
                           plan['owner'] + 'Plant') for i, plan in enumerate(plans)]
    owners = {(i, plan['tx_id'], False): plan['owner'] for i, plan in enumerate(plans)}
    owners.update({(i, plan['rx_id'], False): f'plant-{i}' for i, plan in enumerate(plans)})
    can = VirtualCan(seed, [BusProfile(1_000_000, 4_000_000, 4)] * 4, owners)
    for plan in plans:
        can.bind_generation(plan['owner'], GENERATION)
    can.schedule_bus_state(1, 140*MS, off=True)
    can.schedule_bus_state(1, 180*MS, off=False)
    model.schedule_fault(210*MS, 1, 'link_down', peer=0)
    model.schedule_fault(280*MS, 1, 'link_up', peer=0)
    trace, commits = [], []
    raw_seq = [0] * 4
    core_ids = {row['name']: UUID(row['uuid']) for row in logging_plan([])['system_core']['periodic']}
    with ExitStack() as owners:
        capture = owners.enter_context(Capture(root, catalog, plans, dataset, boots[0], seed))
        process = owners.enter_context(open_native(build))
        native = NativeVehicle(process, boots, plans)
        if native.revision() != dataset.identity:
            raise RuntimeError('Generated package and loaded calibration disagree')
        calibration = LocalCalibration(catalog, dataset, native, authorize=authorized, journal=capture)
        engineers = [EngineeringSession(role, calibration=calibration, authorize=authorized)
                     for role in ('operator', 'reader')]
        sources = {app['outputs'][0]: app['output_slot'] for app in plans}
        acquisition = AcquisitionManager((boots[0], GENERATION), sources.values(), authorized)
        measurement = [acquisition.open(eng.principal, expires_ns=10**9, now_ns=0) for eng in engineers]
        for token in measurement:
            acquisition.subscribe_many(token, ((slot, 0, 4) for slot in sources.values()))
        now = 0
        if multicast:
            streams = start_relays(owners, acquisition, sources, plans, boots, catalog.sha256, lambda: now)
        else:
            relay = Profiles(acquisition, sources)
            telemetry = acquisition.open('reader', expires_ns=10**9, now_ns=0)
            relay.attach(telemetry, list(sources), 0)
        peers = [Peer(plans[app['peer_core']], app, model, native) for app in plans if app['peer']]
        cursor = len(model.trace)
        selections = [Selection() for _ in plans]
        installed = [None] * 4
        core_seq = 0

        def bus_event(event):
            nonlocal core_seq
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
            if not tx and event.rx != 'RX_DELIVERED':
                return
            frame = req.frame
            raw_seq[bus] += 1
            invalid = (bus == 2 and 285*MS <= event.time_ns < 315*MS and not tx)
            quality = 0 if invalid else 1
            if not tx:
                native.expect(f'rx {bus} {raw_seq[bus]} {event.started_ns} {event.time_ns} {quality} '
                              f'{frame.payload.hex()}', 'rx 0')
            capture.raw.append(RawFrame(boots[bus//2], bus, raw_seq[bus], 0, event.started_ns, event.time_ns,
                                        quality, frame.payload, frame.fd, frame.brs, frame.identifier, frame.dlc,
                                        frame.extended, tx, req.application_request_id or 0))

        for now in range(0, STOP + 1, 5*MS):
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
            cursor = len(model.trace)
            if now == 200*MS:
                capture.calibration(engineers[0], plans[0], calibration.active, native, now)
            if now == 220*MS:
                engineers[0]._check('stimulate', plans[0]['inputs'][0])
                for lane, value in ((0, 10.0), (3, 360.0)):
                    selections[lane].enable(engineers[0], now, 10, 60*MS, [[0, value]])
            if now % (10*MS) == 0:
                for i, value in enumerate(sensor_values(now, seed)):
                    field = plant_tx[i].fields[0].name
                    trace.append(asdict(can.submit(i, f'plant-{i}', plant_tx[i].encode({field: value}),
                                                    now, now + 5*MS)))
            for i, plan in enumerate(plans):
                if now % plan['period_ns']:
                    continue
                chosen = selections[i].select(now)
                if installed[i] != chosen:
                    native.expect(f'stim {i} ' + ' '.join(map(str, chosen or (0, 0, 0, 0))), 'stimulation')
                    installed[i] = chosen
                row, tx = native.step(i, now, deadline_met=(i, now) != (0, 190*MS))
                if tx:
                    if tx.bus != i or tx.accepted_ns != now or tx.generation != GENERATION:
                        raise RuntimeError('Native CAN request outside its deployment and release')
                    trace.append(asdict(can.submit(tx.bus, plan['owner'], tx.frame, tx.earliest_ns, tx.deadline_ns,
                                                    priority=tx.priority, application_request_id=tx.request_id,
                                                    generation=tx.generation)))
                if row is None:
                    continue
                source = native.request(f'input {i}').split()
                if len(source) != 7 or source[0] != 'input':
                    raise RuntimeError('Original input evidence unavailable')
                row = replace(row, input_origin=InputOrigin(*map(int, source[1:4]), chosen[0] if chosen else 0,
                                                           *map(int, source[4:])))
                capture.rows.append(row)
                acquisition.publish((boots[0], GENERATION), row.slot, row.source_ns, row, now_ns=now)
                for peer in peers:
                    if peer.source is plan:
                        peer.send(row)
                commits.append({'core': i, 'release': row.release, 'commit': row.commit, 'time_ns': now,
                                'value': unpack('<d', row.bits.to_bytes(8, 'little'))[0],
                                'quality': row.quality, 'revision': row.parameter_revision.hex(),
                                'original': asdict(row.input_origin), 'requested_id': tx.request_id if tx else None})
            relayed = pump_relays(streams) if multicast else relay.poll(telemetry, now)['observations']
            for slot_id, slot in sources.items():
                samples = relayed[slot_id]['samples']
                for token in measurement:
                    local, lost = acquisition.drain(token, slot, now_ns=now)
                    measured = [observation_json(row) if multicast else row for _, row in local]
                    if lost or relayed[slot_id]['dropped'] or measured != samples:
                        raise RuntimeError('Reference Engineering clients disagree on committed data')
            if now % (80*MS) == 0:
                capture.flush(now)

        for event in can.advance(STOP + MS):
            bus_event(event)
        names = ('accepted', 'bus_off', 'expired', 'queue_full', 'invalid', 'denied', 'stale',
                 'peak', 'deadline_misses')
        counters = [dict(zip(names, map(int, native.request(f'diagnostics {i}').split()[1:]), strict=True))
                    for i in range(4)]
        providers = {}
        for lane, diag in enumerate(can.diagnostics()):
            providers[f'System.Can.{lane}.Tx'] = (sum(
                event['state'] == 'SENT' and event['bus'] == lane and
                event['request']['application_request_id'] is not None for event in trace), STOP + MS)
            providers[f'System.Core.{lane}.DeadlineMiss'] = (counters[lane]['deadline_misses'], STOP + MS)
            providers[f'System.Can.{lane}.Drops'] = (diag['outcomes'].get('DROPPED', 0), STOP + MS)
            providers[f'System.Can.{lane}.State'] = (3 if diag['off'] else 1, STOP + MS)
        capture.flush(STOP + MS)
        capture.writer.submit(Window(core=tuple(core_samples(providers, STOP + MS)), end_ns=STOP + MS))
        final_revision = native.revision()
        process.stdin.write('quit\n')
        process.stdin.flush()
        if process.wait(timeout=5):
            raise RuntimeError('Reference applications did not shut down cleanly')
    return {'seed': seed, 'catalog': catalog.sha256, 'initial_revision': dataset.identity,
            'final_revision': final_revision, 'admission': design['admission'], 'commits': commits,
            'native_tx_diagnostics': counters,
            'virtual_can': can.diagnostics(), 'wire': model.trace, 'can': trace,
            'capture': {key: capture.report[key] for key in ('status', 'segments', 'bytes_committed', 'dropped_windows',
                                                             'dropped_raw', 'dropped_core', 'dropped_observations')}}


def run(build, root, seed, *, multicast=False):
    root.mkdir(exist_ok=True, parents=True)
    result = simulate(build, root, seed, multicast=multicast)
    if any(value for key, value in result['capture'].items() if key.startswith('dropped_')):
        raise RuntimeError(f"Unadmitted loss in the reference recorder: {result['capture']}")
    snapshot = {}

    class DownloadClient:
        def call(self, cmd, **fields):
            if not authorized('reader', 'read', 'recording'):
                raise PermissionError('Reference recording read denied')
            return transfer(root, cmd, fields, snapshot)

    client = DownloadClient()
    session, = client.call('session-list')
    download(client, session, root / 'download')
    record = SessionRecording(root / 'download')
    result['historical_revisions'] = sorted({item[-2] for item in record.dataset_revisions()})
    selected = {channel.name: channel for channel in record.parts
                if channel.name.rsplit('.', 1)[-1] in {'Sideslip', 'TorqueLimit', 'CoolingRequest', 'PowerLimit'}}
    window = TimeWindow(0, 1)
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
    args = parser.parse_args()
    print(json.dumps(run(args.build, args.root, args.seed, multicast=args.multicast), indent=2, default=lambda raw: raw.hex()))


if __name__ == '__main__':
    main()
