"""Compose existing Engineering and recording services over a local native project."""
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
    def __init__(self, process, dataset, journal, authorize, payload):
        slot, = process.record_outputs.values()
        if not 1_000_000 <= process.period <= 1_000_000_000:
            raise ValueError('Loopback Host projects require a 1 ms to 1 s period')
        table = LoggingTable.compile(process.logging, process.catalog, channel_limit=1, rate_limit=256)
        if any(selection.object_id not in process.record_outputs or selection.interval_ns < process.period
               for selection in table.selections):
            raise ValueError('Logging Table exceeds the admitted project output or release rate')
        super().__init__(process, dataset, process.boot, journal, 'operator',
                         editable=True, authorize=authorize, primary_slot=slot, generation=1)
        self.can_observer = CanObserver()
        self.payload = payload
        self.route = process.configuration['rx_route']
        self.tick_interval = process.period / 1e9

    def core_diagnostics(self):
        return core_samples({}, self.tick)

    def call(self, cmd, args, *, now=None, engineering=None):
        if cmd == 'frame':
            row = self.bank.frame(self.payload)
            self.tick = row.dispatch_ns
            if (row.boot.hex(), row.generation, row.slot) != (self.boot, 1, self.primary_slot):
                raise RuntimeError('Native project publication context changed')
            raw = RawFrame(self.boot, self.route['bus'], row.source_seq, 0, self.tick, self.tick,
                           1, self.payload, False, False, self.route['identifier'], 8)
            self.can_observer.observe(raw, None)
            if self.writer:
                self.record_raw.append(raw)
                if len(self.record_raw) >= 128:
                    self.flush_recording()
            self._publish_committed(row)
            return row.commit
        if cmd == 'record-start':
            args = {'logging_table': self.bank.logging, **args}
            if 'retention' in args or 'trigger_rules' in args:
                raise ValueError('This Host project profile admits continuous recording')
        return super().call(cmd, args, now=self.tick, engineering=engineering)


@contextmanager
def open_project_device(manifest, journal, authorize, payload):
    if len(payload) != 8:
        raise ValueError('Select eight CAN payload bytes for the loopback stimulus')
    with open_local_project(Path(manifest)) as (process, dataset):
        host = LocalProjectHost(process, dataset, FileJournal(journal), authorize, payload)
        # Verify the first scheduled native publication before advertising HELLO.
        host.call('frame', {})
        try:
            yield host
        finally:
            host.stop_recording()
