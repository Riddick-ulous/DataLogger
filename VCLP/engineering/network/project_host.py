"""Compose existing Engineering and recording services over a local native project."""
from collections import deque
from contextlib import contextmanager
import fcntl
from pathlib import Path
import sys
from time import monotonic_ns
from tempfile import TemporaryDirectory

from core.can.frame import CanFrame
from engineering.cli.__main__ import HostClient
from engineering.network.can_observer import CanObserver
from engineering.sysadmin.project_process import open_local_project, verify_local_project
from engineering.sysadmin.rx_profile import route_frame, route_key
from engineering.sysadmin.streaming_profile import streaming_profile
from services.calibration.working import WorkingCalibration
from services.capture.raw import RawFrame
from services.logging.plan import LoggingTable
from services.mdf.segment_writer import Window
from services.measurement.native_publications import NativePublicationReceiver


class LocalProjectHost(HostClient):
    def __init__(self, process, dataset, journal, authorize, payload, variable_rx=False,
                 native_writer=None, native_can_writer=None):
        slot = process.primary_slot
        self.streaming = streaming_profile(process.configuration.get('streaming', {}))
        self.snapshots = 'extra_rx' in process.configuration
        if variable_rx and not self.snapshots:
            raise ValueError('Rebuild the local project to enable variable RX')
        if not (500_000 if process.autonomous_mode else 1_000_000) <= process.period <= 1_000_000_000:
            raise ValueError('Loopback Host projects require a 1 ms to 1 s period')
        table = LoggingTable.compile(process.logging, process.catalog, **process.logging_limits)
        if any(selection.object_id not in process.record_outputs or selection.interval_ns < process.owner_tick_ns
               for selection in table.selections):
            raise ValueError('Logging Table exceeds the admitted project bindings or release rate')
        super().__init__(process, dataset, process.boot, journal, 'operator',
                         editable=True, authorize=authorize, primary_slot=slot, generation=1,
                         native_writer=native_writer, native_can_writer=native_can_writer)
        self.service.history.update(journal.history)
        self.can_observer = CanObserver()
        primary = process.configuration['rx_route']
        self.primary_frame = (primary['bus'], route_frame(primary, payload))
        self.admitted_rx = {route_key(route['bus'], route_frame(route))
                            for route in [primary, *process.configuration.get('extra_rx', [])]}
        self.admitted_buses = {route[0] for route in self.admitted_rx}
        self.variable_rx = variable_rx
        self.independent_rx = process.configuration.get('independent_rx') is True
        self.release_wall_ns = monotonic_ns()
        self.last_rx_ns = 0
        self.rx_queue = deque()
        self.rx_dropped = 0
        self.recording_rx_drops = 0
        self.last_samples = ()
        self.last_observed = {}
        if variable_rx and not self.independent_rx:
            self.rx_queue.append(self.primary_frame)
        self.tick_interval = None if process.autonomous_mode else process.owner_tick_ns / 1e9
        self.process = process
        self.native_publication_supported = sys.platform == 'linux'
        self.native_publication_receiver = None
        self.native_publication_directory = None
        self.native_publication_fault = None
        self.native_trigger_failures = []
        self.native_publication_cycle_budget = 8
        self.native_publication_estimated_blocks = 0

    def sync_native_publications(self):
        if not self.native_publication_supported:
            self.native_publication_slots.clear()
            return
        selected = set()
        native_slots = {self.primary_slot, *self.process.application_slots}
        for object_id, route in self.measurement_ids.items():
            if self.acquisition.routes.get(route):
                slot = self.primary_slot if route == self.observation else route[1]
                if slot in native_slots:
                    selected.add(slot)
        # Trigger rules subscribe only to their admitted Boolean source slots.
        # This keeps the optional bridge bounded and avoids forwarding the
        # full authored publication stream for trigger evaluation.
        if self.native_recording is not None:
            selected.update(rule.slot for rule in self.trigger_rules)
        if len(selected) > 256:
            raise ValueError('Native Measurement/Telemetry selection exceeds admitted union')
        if not selected:
            if self.native_publication_receiver is not None:
                self.process.publication_stop()
                self.native_publication_receiver.unlink()
                self.native_publication_receiver = None
                self.native_publication_directory.cleanup()
                self.native_publication_directory = None
            self.native_publication_slots.clear()
            return
        bindings = self.process.publication_bindings(selected)
        periods = {binding.task: self.process.task_period_ns(binding.task) for binding in bindings.values()}
        estimated = sum((25_000_000 + period - 1) // period for period in periods.values())
        cycle_budget = min(64, max(1, estimated))
        receiver = self.native_publication_receiver
        if receiver is None:
            directory = TemporaryDirectory(prefix='vclp-publications-')
            path = Path(directory.name) / 'commits.fifo'
            candidate = NativePublicationReceiver.create(
                path, boot=bytes.fromhex(self.boot), bindings=bindings,
                source_bindings=self.process.publication_source_bindings(),
                max_blocks_per_cycle=cycle_budget).open()
            try:
                self.process.publication_start(candidate)
            except BaseException:
                candidate.unlink()
                directory.cleanup()
                raise
            self.native_publication_receiver = candidate
            self.native_publication_directory = directory
        elif receiver.bindings != bindings:
            previous = receiver.bindings
            receiver.replace_bindings(bindings)
            try:
                self.process.publication_select(receiver)
            except BaseException:
                receiver.replace_bindings(previous)
                raise
            receiver.max_blocks_per_cycle = cycle_budget
        else:
            receiver.max_blocks_per_cycle = cycle_budget
        self.native_publication_cycle_budget = cycle_budget
        self.native_publication_estimated_blocks = estimated
        self.native_publication_slots = set(selected)
        self.native_publication_fault = None

    def acquire(self, now):
        super().acquire(now)
        receiver = self.native_publication_receiver
        if receiver is None:
            return
        for commit in receiver.drain():
            for row in commit.observations:
                trigger_slot = False
                if self.native_recording is not None:
                    for rule in self.trigger_rules:
                        if row.slot != rule.slot:
                            continue
                        trigger_slot = True
                        request = rule.observe(row, row.source_ns)
                        if request is None:
                            continue
                        targets = (self.native_recording,
                                   *(session for session, _, _ in self.record_groups.values()))
                        accepted = False
                        for session in targets:
                            try:
                                accepted = session.activate_burst(request.timestamp_ns,
                                                                  request.rule or rule.identity,
                                                                  source=row) or accepted
                            except (OSError, RuntimeError, ValueError) as error:
                                if len(self.native_trigger_failures) < 8:
                                    self.native_trigger_failures.append({"rule": rule.identity,
                                                                         "group": session.group,
                                                                         "error": str(error)})
                                self.trigger_rejections += 1
                        if not accepted:
                            self.trigger_rejections += 1
                route = self.observation if row.slot == self.primary_slot else self.measurement_routes.get(row.slot)
                if route is None:
                    if not trigger_slot:
                        receiver.malformed += 1
                    continue
                self.acquisition.publish((row.boot.hex(), row.generation), route,
                                         row.source_ns, row, now_ns=self.tick)
        # AcquisitionManager expires leases during publication. Reflect the
        # resulting route set before the next native owner release.
        try:
            self.sync_native_publications()
        except (OSError, RuntimeError, ValueError) as error:
            self.native_publication_fault = str(error)

    def core_diagnostics(self):
        return super().core_diagnostics()

    def status_metadata(self):
        publication = (self.process.publication_status() if self.native_publication_supported
                       else {'active': False, 'available': False})
        receiver = self.native_publication_receiver
        publication['receiver_malformed'] = 0 if receiver is None else receiver.malformed
        publication['receiver_transport_lost'] = 0 if receiver is None else receiver.transport_lost
        publication['receiver_cycle_budget'] = self.native_publication_cycle_budget
        publication['estimated_blocks_per_25ms'] = self.native_publication_estimated_blocks
        publication['failure'] = self.native_publication_fault
        try:
            owner = self.process.core_snapshot()
            owner_status = {'available': True, **owner}
        except (OSError, RuntimeError, ValueError) as error:
            owner_status = {'available': False, 'error': str(error)}
        return {'authored_publication': publication, 'native_owner': owner_status,
                'native_trigger_failures': list(self.native_trigger_failures)}

    def ingress_time(self):
        if self.process.autonomous_mode:
            return self.process.autonomous_ingress_time()
        elapsed = max(0, monotonic_ns() - self.release_wall_ns)
        return self.tick + min(elapsed, self.bank.owner_tick_ns - 1)

    def capture_rx(self, bus, frame, stamp):
        self.seq += 1
        self.last_rx_ns = stamp
        raw = RawFrame(self.boot, bus, self.seq, 0, stamp, stamp,
                       1, frame.payload, frame.fd, frame.brs, frame.identifier, frame.dlc, frame.extended)
        self.can_observer.observe(raw, None)
        if self.writer:
            self.record_raw.append(raw)
            if len(self.record_raw) >= 128:
                self.flush_recording()

    def call(self, cmd, args, *, now=None, engineering=None):
        if self.process.autonomous_mode and cmd == 'frame':
            raise RuntimeError('Manual task release is unavailable for an autonomous owner')
        if cmd == 'can-frame' and (self.variable_rx or self.process.autonomous_mode):
            engineering._check('record', 'capture')
            bus, flags, payload = args['bus'], args['flags'], args['payload']
            if (type(bus) is not int or type(flags) is not int or flags & ~13
                    or not isinstance(payload, str) or len(payload) > 128):
                raise ValueError('Frame is outside the admitted passive RX routes')
            frame = CanFrame(args['id'], bytes.fromhex(payload), args['dlc'],
                             extended=bool(flags & 1), fd=bool(flags & 4), brs=bool(flags & 8))
            if (bus not in self.admitted_buses if self.independent_rx
                    else route_key(bus, frame) not in self.admitted_rx):
                raise ValueError('Frame is outside the admitted passive RX routes')
            if self.independent_rx:
                # The autonomous native RX command returns its authoritative
                # receive time. Do not spend a second synchronous owner
                # request querying a timestamp that this command replaces.
                stamp = (0 if self.process.autonomous_mode else self.ingress_time()) if now is None else now
                # Preserve the admitted BRS bit through native Raw CAN as
                # well as IDE/FD. ProjectRuntime validates the complete
                # physical-equivalent flag mask (IDE=1, FD=4, BRS=8).
                wire = flags & 13
                stamp = self.bank.receive(bus, frame.identifier, frame.payload, wire, stamp)
                self.capture_rx(bus, frame, stamp)
                return {'accepted': True, 'rx_ns': stamp, 'dropped': self.rx_dropped}
            if len(self.rx_queue) >= 16:
                self.rx_dropped += 1
                if self.writer:
                    self.recording_rx_drops += 1
                return {'queued': False, 'dropped': self.rx_dropped}
            self.rx_queue.append((bus, frame))
            return {'queued': True, 'dropped': self.rx_dropped}
        if cmd == 'frame':
            bus, frame = self.primary_frame
            if self.variable_rx:
                if self.independent_rx:
                    # One primary frame verifies startup. Later releases run independently.
                    frame = None if self.tick else frame
                else:
                    bus, frame = self.rx_queue.popleft() if self.rx_queue else (bus, None)
            native_active = self.native_publication_supported and bool(
                self.native_publication_slots or self.native_recording is not None)
            legacy_observer = any(
                self.acquisition.routes.get(route) and
                (self.primary_slot if route == self.observation else route[1]) not in self.native_publication_slots
                for route in self.measurement_ids.values())
            if native_active and not legacy_observer and self.writer is None and self.logging_capture is None:
                stamp = self.process.tick(bus, frame.identifier if frame else 0,
                                          frame.payload if frame else None,
                                          (int(frame.extended) | (4 if frame.fd else 0)) if frame else 0)
                self.tick = stamp
                self.release_wall_ns = monotonic_ns()
                if frame is not None:
                    self.capture_rx(bus, frame, stamp)
                return None
            if self.snapshots:
                flags = (int(frame.extended) | (4 if frame.fd else 0)) if frame else 0
                row, inputs = self.bank.sample(bus, frame.identifier if frame else 0,
                                               frame.payload if frame else None, flags)
            else:
                row, inputs = self.bank.frame(frame.payload), ()
            self.tick = self.bank.sample_time if self.snapshots else row.dispatch_ns
            self.release_wall_ns = monotonic_ns()
            if row is not None and (row.boot.hex(), row.generation, row.slot) != (self.boot, 1, self.primary_slot):
                raise RuntimeError('Native project publication context changed')
            self.last_samples = (row, *inputs) if row is not None else tuple(inputs)
            self.last_observed.update((sample.slot, sample) for sample in self.last_samples)
            for sample in inputs:
                if sample.slot in self.native_publication_slots:
                    continue
                self.acquisition.publish((self.boot, 1), self.measurement_routes[sample.slot],
                                         sample.source_ns, sample, now_ns=self.tick)
            if frame is not None:
                self.capture_rx(bus, frame, self.tick)
            drops, traces = self.bank.lookups(self.last_samples)
            self.trace_losses += drops
            if drops and self.writer is not None and self.record_lookups:
                self.writer.fail_input(RuntimeError('Native Active Cell trace capacity exhausted'))
            for source, token, ordinal, payload in traces:
                self.publish_lookup(source, token, ordinal, 0, payload)
            if row is not None:
                self._publish_committed(row, inputs)
                return row.commit
            if self.logging_capture is not None:
                self.log_publications(inputs)
            return None
        if cmd == 'record-start':
            if args.get('backend', 'python') != 'native':
                args = {'logging_table': self.bank.logging, **args}
            result = super().call(cmd, args, now=self.tick, engineering=engineering)
            self.recording_rx_drops = 0
            if args.get('backend') == 'native':
                return result
            samples = tuple(row for row in self.last_observed.values() if not row.parameter_revision
                            or row.parameter_revision.hex() == self.service.active.identity)
            self._record_samples(self.logging_capture.observe(samples, self.tick))
            self._advance_logging()
            return result
        if cmd == 'status' and self.variable_rx:
            return super().call(cmd, args, now=self.tick, engineering=engineering) | {
                'project_rx': {'received': self.seq, 'queued': len(self.rx_queue), 'dropped': self.rx_dropped}}
        return super().call(cmd, args, now=self.tick, engineering=engineering)

    def stop_recording(self, *, invalidated=False):
        if self.writer and self.recording_rx_drops:
            self.flush_recording()
            self.writer.submit(Window(terminal_loss=self.recording_rx_drops, end_ns=max(self.tick, self.last_rx_ns)))
        return super().stop_recording(invalidated=invalidated)

    def close_publications(self):
        if self.native_publication_receiver is not None:
            self.process.publication_stop()
            self.native_publication_receiver.unlink()
            self.native_publication_receiver = None
            self.native_publication_directory.cleanup()
            self.native_publication_directory = None
            self.native_publication_cycle_budget = 8
            self.native_publication_estimated_blocks = 0
        self.native_publication_slots.clear()

    def apply_calibration_boundary(self, eng, tx, now, *, reconcile=False):
        # A calibration window may also contain raw RX observed after the last task release.
        return super().apply_calibration_boundary(eng, tx, max(now, self.last_rx_ns), reconcile=reconcile)


@contextmanager
def open_project_device(manifest, journal, authorize, payload, variable_rx=False, startup_dataset=None,
                        native_writer=None, native_can_writer=None, autonomous=False):
    working = WorkingCalibration(journal, startup_dataset)
    with journal.with_name(journal.name + '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        startup_rx = None
        if autonomous:
            _, inspected, _ = verify_local_project(Path(manifest))
            route = inspected.descriptor['rx_route']
            frame = route_frame(route, payload)
            startup_rx = (route['bus'], frame.identifier,
                          int(frame.extended) | (4 if frame.fd else 0), payload)
        with open_local_project(Path(manifest), startup=working.startup,
                                autonomous=autonomous, startup_rx=startup_rx) as (process, dataset):
            host = LocalProjectHost(process, dataset, working, authorize, payload, variable_rx,
                                    native_writer, native_can_writer)
            if autonomous:
                deadline = monotonic_ns() + 5_000_000_000
                while monotonic_ns() < deadline:
                    status = process.autonomous_status()
                    host.tick = status['logical_time_ns']
                    if status['faulted']:
                        raise RuntimeError('Autonomous native project faulted during startup')
                    if status['executed_releases'] and process.autonomous_output_valid():
                        break
                else:
                    raise RuntimeError('Autonomous native project did not publish an initial valid output')
            else:
                # Verify the first scheduled native publication before advertising HELLO.
                host.call('frame', {})
                if not host.last_samples[0].quality & 1:
                    raise RuntimeError('Initial native project output is invalid')
            try:
                yield host
            finally:
                if host.writer:
                    host.recording_rx_drops += len(host.rx_queue)
                host.stop_recording()
                host.close_publications()
