"""Read-only authored SIL diagnostics from live owners and existing counters."""
from collections import Counter


class AuthoredDiagnostics:
    def __init__(self, participants, model, can, writer=None, *, calibration=None, deployment=None):
        self.participants, self.model, self.can, self.writer = participants, model, can, writer
        self.calibration, self.deployment = calibration, deployment
        self.commits = {}
        self.outcomes = Counter()
        self.trace_cursor = 0

    def observe(self, rows):
        for row in rows:
            self.commits[row.node, row.task] = row
        for index in range(self.trace_cursor, len(self.model.trace)):
            event = self.model.trace[index]
            if event['kind'] == 'packet':
                self.outcomes[event['outcome']] += 1
            if event['kind'] in {'network_drop', 'wire_error', 'peer_error'}:
                self.outcomes[event['kind']] += 1
        self.trace_cursor = len(self.model.trace)

    def snapshot(self):
        nodes = {}
        for node in (1, 2):
            owner = self.participants.get(node)
            if owner is None:
                nodes[node] = {'health': 'UNAVAILABLE'}
                continue
            live = owner.process.poll() is None
            native = None
            if live and hasattr(owner, 'core_snapshot'):
                try:
                    candidate = owner.core_snapshot()
                    if (candidate['node'] != node or candidate['boot'] != owner.boot or
                            candidate['generation'] != owner.deployment_generation()):
                        raise RuntimeError('participant diagnostic identity mismatch')
                    native = candidate
                except (OSError, RuntimeError, ValueError):
                    native = None
            tasks = {}
            for task, core in owner.tasks.items():
                row = self.commits.get((node, task))
                verified = row is not None and row.boot.hex() == owner.boot and live
                tasks[task] = {'core': core, 'last_published_release': row.release if verified else None,
                               'last_commit': row.commit if verified else None}
            nodes[node] = {'health': 'RUNNING' if live else 'STOPPED', 'boot': owner.boot,
                           'tasks': tasks, 'native_snapshot': native}
        recording = None
        if self.writer is not None:
            retained = self.writer.retention
            started = retained.started_ns if retained is not None else None
            elapsed = self.model.now_ns - started if started is not None else 0
            committed = self.writer.bytes_committed
            recording = {'open': not self.writer.closed, 'fault': self.writer.failure is not None,
                         'committed_segments': self.writer.segments, 'queue_peak': self.writer.peak_depth,
                         'queue_depth': self.writer.queue.qsize(), 'queue_capacity': self.writer.queue.maxsize,
                         'committed_bytes': committed, 'committed_bytes_per_logical_second':
                         committed * 10**9 // elapsed if elapsed > 0 else None,
                         'retention_capacity_bytes': retained.profile.bytes if retained else None,
                         'retained_bytes': retained.status['retained_bytes'] if retained else None,
                         'dropped_windows': self.writer.dropped, 'dropped_raw': self.writer.dropped_raw,
                         'failed_windows': self.writer.failed_windows, 'failed_raw': self.writer.failed_raw}
        calibration = None
        if self.calibration is not None:
            service = self.calibration.service
            tx = service.pending
            calibration = {'active_dataset': service.active.identity, 'fault': service.fault,
                           'pending': str(tx.identity) if tx else None,
                           'outcome': service.transactions[tx.identity][1] if tx else None,
                           'scheduled_boundary_ns': self.calibration.stamp}
        return {'logical_ns': self.model.now_ns, 'nodes': nodes, 'can': self.can.bus.diagnostics(),
                'transport_outcomes': dict(self.outcomes), 'recording': recording, 'calibration': calibration,
                'deployment': self.deployment() if self.deployment is not None else None}
