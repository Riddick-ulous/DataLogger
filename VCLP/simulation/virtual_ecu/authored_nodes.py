"""Trusted local SIL adapter for an admitted authored Host placement."""
from contextlib import contextmanager
import subprocess

from core.wire.recovery import RecoveringReceiver
from engineering.sysadmin.project_process import ProjectProcess, verify_local_project
from services.mdf.committed import Observation
from simulation.virtual_ecu.peer_recovery import RecoveryLink, VirtualWirePeer


class AuthoredNode(ProjectProcess):
    def __init__(self, process, project, deployment, node, boot):
        super().__init__(process, project.catalog, project.gain, boot, project.descriptor,
                         project.logging, project.period, deployment)
        self.node = node
        self.tasks = {entry['task']: entry['core'] for entry in self.configuration['placement']['participants']
                      if entry['node'] == node}
        groups = [(9, project.descriptor), *enumerate(project.descriptor.get('applications', ()), 10),
                  *((item['id'], item) for item in project.descriptor.get('tasks', ()))]
        self.parameter_bindings = [binding for task, group in groups if task in self.tasks
                                   for binding in group['bindings']['bindings'] if binding['parameter']]
        self.slots = {slot: (task, core) for slot, (_, task, core) in self.application_slots.items()
                      if task in self.tasks}
        if 9 in self.tasks:
            self.slots[self.primary_slot] = (9, self.tasks[9])

    def advance(self, now):
        result, *records = self.request(f'advance {now}').split('|')
        if result != f'node {now}':
            raise RuntimeError(f'Native RT-{self.node} rejected logical release at {now}: {result}')
        return self._observations(records, now)

    def publication_snapshot(self):
        result, *records = self.request('snapshot').split('|')
        if result != 'snapshot':
            raise RuntimeError('Authored native publication snapshot unavailable')
        return self._observations(records)

    def _observations(self, records, now=None):
        rows = tuple(map(Observation.from_native_line, records))
        seen = set()
        for row in rows:
            if (row.slot in seen or self.slots.get(row.slot) != (row.task, row.core)
                    or (row.boot.hex(), row.node, row.generation) != (self.boot, self.node, 1)
                    or (now is not None and row.dispatch_ns != now)):
                raise RuntimeError('Native publication violates local task admission')
            seen.add(row.slot)
        return rows

    def deployment_generation(self):
        message = self.request('deployment').split()
        if len(message) != 3 or message[:2] != ['deployment', str(self.node)]:
            raise RuntimeError('Native authored deployment generation unavailable')
        return int(message[2])

    def mirror(self, source, generation, epoch, sequence, records, *, stream=1):
        fields = ' '.join(f'{slot} {stamp} {quality} {bits}' for slot, stamp, quality, bits in records)
        selector = f'{stream} ' if 'peer_groups' in self.configuration else ''
        if self.request(f'peer {source} {selector}{generation} {epoch} {sequence} {fields}') != 'peer 0':
            raise RuntimeError('Native peer Store rejected the admitted group')


@contextmanager
def open_authored_node(manifest_path, node, boot, start_ns, *, deployment_generation=1,
                       expected_manifest=None):
    """Run a local project executable already trusted by the SIL operator."""
    manifest, project, executable = verify_local_project(manifest_path)
    if expected_manifest is not None and manifest != expected_manifest:
        raise ValueError('Trusted local manifest changed after admission')
    if node not in (1, 2) or not any(item['node'] == node
                                     for item in project.descriptor.get('placement', {}).get('participants', [])):
        raise ValueError('No admitted authored tasks on this RT node')
    with subprocess.Popen([executable, '--rt-a' if node == 1 else '--rt-b', boot, str(start_ns),
                           str(deployment_generation)],
                          cwd=executable.parent, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True) as process:
        runtime = AuthoredNode(process, project, manifest.identity, node, boot)
        try:
            if (runtime.reply() != 'loaded' or runtime.revision() != project.dataset.identity
                    or runtime.request('begin') != 'ready'
                    or runtime.deployment_generation() != deployment_generation):
                raise RuntimeError('Native authored RT startup failed')
            yield runtime
            if process.poll() is None:
                process.stdin.write('quit\n')
                process.stdin.flush()
                if process.wait(timeout=5):
                    raise RuntimeError('Native authored RT shutdown failed')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()


class AuthoredPeer:
    """Map a placement's complete RT-to-RT group through existing ICD-04 recovery."""

    def __init__(self, model, source, destination, catalog, deployment, placement, *, group=None):
        task_nodes = {item['task']: item['node'] for item in placement['participants']}
        self.types = dict(sorted((catalog.handle(edge['object_id']).index, edge['type'])
                                 for edge in placement['peer_edges']
                                 if task_nodes[edge['source_task']] == source
                                 and task_nodes[edge['destination_task']] == destination))
        self.stream = group['stream'] if group else 1
        if group:
            self.types = dict(sorted((catalog.handle(identity).index, scalar) for identity, scalar in group['objects'].items()))
        self.model, self.source, self.destination = model, source, destination
        self.wire = VirtualWirePeer(source, destination, self.stream, 1, catalog.sha256, deployment, self.types,
                                    self.invalid_group())
        self.receiver = RecoveringReceiver(source + 1, destination + 1, self.stream, 1, catalog.sha256,
                                           deployment, self.types)
        self.baseline = self.receiver.receiver
        self.current = None
        self.destination_boot = None
        model.attach_recovery_link(RecoveryLink(model, self.wire, self.receiver))

    def invalid_group(self):
        return tuple((slot, 16, kind, 0, 0) for slot, kind in self.types.items())

    def clear_source(self):
        self.wire.records = self.invalid_group()
        self.wire.sequence = 0xffffffff
        self.wire.base_time_ns = None

    def publish(self, rows, delay_ns=1):
        selected = {row.slot: row for row in rows if row.slot in self.types}
        if selected.keys() != self.types.keys():
            if selected:
                raise RuntimeError('Admitted authored group requires coincident source releases')
            return
        base = min(row.source_ns for row in selected.values())
        records = tuple((slot, row.quality, row.type, row.source_ns - base, row.bits)
                        for slot, row in sorted(selected.items()))
        self.wire.publish(self.model, records, delay_ns, base_time_ns=base)

    def update(self, runtime):
        current = self.receiver.current
        reset = (self.baseline is not self.receiver.receiver or self.destination_boot != runtime.boot)
        if not reset and current is self.current:
            return
        if current is None:
            epoch = self.model.nodes[self.source].clock_epoch
            runtime.mirror(self.source, 1, epoch, 0,
                           [(slot, self.model.now_ns, 16, 0) for slot in self.types], stream=self.stream)
        else:
            header, records = current
            runtime.mirror(self.source, header.generation, header.epoch, header.sequence,
                           sorted((slot, header.base_time_ns + offset, quality | (16 if reset else 0), bits)
                                  for slot, quality, _, offset, bits in records), stream=self.stream)
        self.baseline = self.receiver.receiver
        self.current, self.destination_boot = current, runtime.boot


def open_authored_peers(model, project, manifest):
    """Create each admitted stream from build metadata and the verified Catalog."""
    placement = project.descriptor['placement']
    return tuple(AuthoredPeer(model, group['source'], group['destination'], project.catalog, manifest.identity,
                              placement, group=group) for group in project.descriptor['peer_groups'])
