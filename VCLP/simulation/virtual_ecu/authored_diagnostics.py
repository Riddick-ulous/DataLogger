"""Read-only authored SIL diagnostics from live owners and existing counters."""
from collections import Counter


class AuthoredDiagnostics:
    def __init__(self, participants, model, can, writer=None):
        self.participants, self.model, self.can, self.writer = participants, model, can, writer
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
            tasks = {}
            for task, core in owner.tasks.items():
                row = self.commits.get((node, task))
                verified = row is not None and row.boot.hex() == owner.boot and live
                tasks[task] = {'core': core, 'last_published_release': row.release if verified else None,
                               'last_commit': row.commit if verified else None}
            nodes[node] = {'health': 'RUNNING' if live else 'STOPPED', 'boot': owner.boot, 'tasks': tasks}
        recording = None
        if self.writer is not None:
            recording = {'open': not self.writer.closed, 'fault': self.writer.failure is not None,
                         'committed_segments': self.writer.segments, 'queue_peak': self.writer.peak_depth,
                         'dropped_windows': self.writer.dropped, 'dropped_raw': self.writer.dropped_raw}
        return {'logical_ns': self.model.now_ns, 'nodes': nodes, 'can': self.can.bus.diagnostics(),
                'transport_outcomes': dict(self.outcomes), 'recording': recording}
