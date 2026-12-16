"""Compose existing Engineering and recording services over a local native project."""
from collections import deque
from contextlib import contextmanager
from pathlib import Path

from core.diagnostics.core_samples import core_samples
from engineering.cli.__main__ import HostClient
from engineering.network.can_observer import CanObserver
from engineering.sysadmin.project_process import open_local_project
from services.calibration.journal import FileJournal
from services.capture.raw import RawFrame
from services.logging.plan import LoggingTable


class LocalProjectHost(HostClient):
    def __init__(self, process, dataset, journal, authorize, payload, variable_rx=False):
        slot, = set(process.record_outputs.values()) - set(process.input_slots.values())
        self.snapshots = 'extra_rx' in process.configuration
        if variable_rx and not self.snapshots:
            raise ValueError('Rebuild the local project to enable variable RX')
        if not 1_000_000 <= process.period <= 1_000_000_000:
            raise ValueError('Loopback Host projects require a 1 ms to 1 s period')
        table = LoggingTable.compile(process.logging, process.catalog, channel_limit=5, rate_limit=256)
        if any(selection.object_id not in process.record_outputs or selection.interval_ns < process.period
               for selection in table.selections):
            raise ValueError('Logging Table exceeds the admitted project bindings or release rate')
        super().__init__(process, dataset, process.boot, journal, 'operator',
                         editable=True, authorize=authorize, primary_slot=slot, generation=1)
        self.can_observer = CanObserver()
        self.payload = payload
        primary = process.configuration['rx_route']
        self.route = (primary['bus'], primary['identifier'])
        self.admitted_rx = {(route['bus'], route['identifier'])
                            for route in [primary, *process.configuration.get('extra_rx', [])]}
        self.variable_rx = variable_rx
        self.rx_queue = deque()
        self.rx_dropped = 0
        self.last_samples = ()
        if variable_rx:
            self.rx_queue.append((*self.route, payload))
        self.tick_interval = process.period / 1e9

    def core_diagnostics(self):
        return core_samples({}, self.tick)

    def call(self, cmd, args, *, now=None, engineering=None):
        if cmd == 'can-frame' and self.variable_rx:
            engineering._check('record', 'capture')
            bus, identifier = args['bus'], args['id']
            if (type(bus) is not int or type(identifier) is not int or (bus, identifier) not in self.admitted_rx
                    or type(args['dlc']) is not int or args['dlc'] != 8
                    or type(args['flags']) is not int or args['flags'] != 0
                    or not isinstance(args['payload'], str) or len(args['payload']) != 16):
                raise ValueError('Frame is outside the admitted passive DLC8 routes')
            payload = bytes.fromhex(args['payload'])
            if len(payload) != 8:
                raise ValueError('Frame requires eight payload bytes')
            if len(self.rx_queue) >= 16:
                self.rx_dropped += 1
                return {'queued': False, 'dropped': self.rx_dropped}
            self.rx_queue.append((bus, identifier, payload))
            return {'queued': True, 'dropped': self.rx_dropped}
        if cmd == 'frame':
            bus, identifier, payload = (*self.route, self.payload)
            if self.variable_rx:
                bus, identifier, payload = self.rx_queue.popleft() if self.rx_queue else (*self.route, None)
            if self.snapshots:
                row, inputs = self.bank.sample(bus, identifier, payload)
            else:
                row, inputs = self.bank.frame(payload), ()
            self.tick = row.dispatch_ns
            if (row.boot.hex(), row.generation, row.slot) != (self.boot, 1, self.primary_slot):
                raise RuntimeError('Native project publication context changed')
            self.last_samples = (row, *inputs)
            for sample in inputs:
                self.acquisition.publish((self.boot, 1), self.measurement_routes[sample.slot],
                                         sample.source_ns, sample, now_ns=self.tick)
            if payload is not None:
                self.seq += 1
                raw = RawFrame(self.boot, bus, self.seq, 0, self.tick, self.tick,
                               1, payload, False, False, identifier, 8)
                self.can_observer.observe(raw, None)
                if self.writer:
                    self.record_raw.append(raw)
                    if len(self.record_raw) >= 128:
                        self.flush_recording()
            self._publish_committed(row, inputs)
            return row.commit
        if cmd == 'record-start':
            args = {'logging_table': self.bank.logging, **args}
            if 'retention' in args or 'trigger_rules' in args:
                raise ValueError('This Host project profile admits continuous recording')
            result = super().call(cmd, args, now=self.tick, engineering=engineering)
            samples = tuple(row for row in self.last_samples if not row.parameter_revision
                            or row.parameter_revision.hex() == self.service.active.identity)
            self._record_samples(self.logging_capture.observe(samples, self.tick))
            self._advance_logging()
            return result
        if cmd == 'status' and self.variable_rx:
            return super().call(cmd, args, now=self.tick, engineering=engineering) | {
                'project_rx': {'received': self.seq, 'queued': len(self.rx_queue), 'dropped': self.rx_dropped}}
        return super().call(cmd, args, now=self.tick, engineering=engineering)


@contextmanager
def open_project_device(manifest, journal, authorize, payload, variable_rx=False):
    if len(payload) != 8:
        raise ValueError('Select eight CAN payload bytes for the loopback stimulus')
    with open_local_project(Path(manifest)) as (process, dataset):
        host = LocalProjectHost(process, dataset, FileJournal(journal), authorize, payload, variable_rx)
        # Verify the first scheduled native publication before advertising HELLO.
        host.call('frame', {})
        try:
            yield host
        finally:
            host.stop_recording()
