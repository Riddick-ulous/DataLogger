"""Catalog-authorized stimulation for an explicitly admitted split Host project."""
from dataclasses import dataclass, replace
import json

from core.config_compiler.runtime_bindings import SCALAR_CODES
from core.stimulation.selection import Selection
from services.mdf.committed import InputOrigin


@dataclass(frozen=True)
class Endpoint:
    node: int
    task: int
    slot: int
    kind: int
    capture_slot: int


class AuthoredStimulation:
    def __init__(self, project, manifest, *, authorize):
        self.catalog, self.deployment, self.authorize = project.catalog, manifest.identity, authorize
        groups = {9: project.descriptor['bindings']}
        groups.update({task: app['bindings'] for task, app in enumerate(project.descriptor['applications'], 10)})
        groups.update({entry['id']: entry['bindings'] for entry in project.descriptor.get('tasks', ())})
        objects = json.loads(self.catalog.export())['objects']
        eligible = {entry['object_id']: entry for entry in objects if entry['kind'] == 'signal'
                    and 'override' in entry['capabilities']}
        self.endpoints = {identity: [] for identity in eligible}
        self.names = {}
        for participant in project.descriptor['placement']['participants']:
            node, task = participant['node'], participant['task']
            for binding in groups[task]['bindings']:
                identity = binding['object_id']
                if binding['readable'] and identity in eligible:
                    signal = eligible[identity]
                    kind = SCALAR_CODES[signal['type']['kind']]
                    index = len(objects) + len(self.names)
                    self.endpoints[identity].append(Endpoint(node, task, binding['token'] & 0xFFFF, kind, index))
                    self.names[index] = f'Stimulation.RT{node}.Task{task}.{signal["name"]}'
        if len(eligible) > 32 or len(self.names) > 64 or any(not endpoints for endpoints in self.endpoints.values()):
            raise ValueError('Stimulation exceeds admitted Catalog input bindings')
        self.controls = {identity: Selection(signal['type'], identity_base=index << 32)
                         for index, (identity, signal) in enumerate(eligible.items())}
        self.installed = {}
        self.incarnations = {}
        self.clock_ns = 0

    def _control(self, actor, identity, action):
        if identity not in self.controls:
            raise ValueError('Signal is not admitted for authored stimulation')
        if not self.authorize(actor, action, identity):
            raise PermissionError('Authored stimulation authorization failed')
        return self.controls[identity]

    def enable(self, actor, identity, now_ns, *, priority, ttl_ns, points, linear=False):
        if type(now_ns) is not int or now_ns < self.clock_ns:
            raise ValueError('Authored stimulation clock cannot move backwards')
        return self._control(actor, identity, 'stimulate').enable(actor, now_ns, priority, ttl_ns, points, linear=linear)

    def disable(self, actor, identity):
        return self._control(actor, identity, 'stimulate').disable(actor)

    def selected(self, actor, identity, now_ns):
        if type(now_ns) is not int or now_ns < self.clock_ns:
            raise ValueError('Authored stimulation clock cannot move backwards')
        return self._control(actor, identity, 'read').select(now_ns)

    def disconnect(self, actor):
        for selection in self.controls.values():
            selection.disable(actor)

    def apply(self, participants, now_ns):
        """Install bounded input selections before dispatch on either node."""
        if type(now_ns) is not int or now_ns < self.clock_ns:
            raise ValueError('Authored stimulation clock cannot move backwards')
        self.clock_ns = now_ns
        if any(node not in (1, 2) or owner.node != node or owner.deployment_id != self.deployment
               or owner.catalog.sha256 != self.catalog.sha256 for node, owner in participants.items()):
            raise ValueError('Stimulation participant belongs to another deployment')
        live = {node: (owner.process.pid, owner.boot) for node, owner in participants.items()
                if owner.process.poll() is None}
        changed = {node for node, incarnation in self.incarnations.items() if live.get(node) != incarnation}
        self.incarnations = live
        for identity, selection in self.controls.items():
            endpoints = self.endpoints[identity]
            if any(endpoint.node in changed for endpoint in endpoints):
                selection.reset()
            selected = selection.select(now_ns)
            if selected:
                source, stamp, expires, bits = selected
                command = source, stamp, expires - 1, bits
            else:
                command = None
            for endpoint in endpoints:
                if endpoint.node in changed:
                    self.installed.pop(endpoint, None)
                if endpoint.node not in live or self.installed.get(endpoint) == command:
                    continue
                args = ' '.join(map(str, command or (0, 0, 0, 0)))
                request = f'stim {endpoint.task} {endpoint.slot} {endpoint.kind} {args}'
                if participants[endpoint.node].request(request) != 'stim 0':
                    raise RuntimeError('Native participant rejected admitted stimulation')
                self.installed[endpoint] = command

    def capture(self, owner, rows):
        """Return one existing MDF Observation per available native input view."""
        if self.incarnations.get(owner.node) != (owner.process.pid, owner.boot):
            raise ValueError('Stimulation capture owner is outside the current incarnation')
        by_task = {row.task: row for row in rows}
        for endpoints in self.endpoints.values():
            for endpoint in endpoints:
                row = by_task.get(endpoint.task)
                if row is None or endpoint.node != owner.node:
                    continue
                header, *fields = owner.request(f'input-view {endpoint.task} {endpoint.slot}').split()
                if header == 'input-view' and fields == ['unavailable']:
                    continue
                if header != 'input-view' or len(fields) != 9:
                    raise RuntimeError('Invalid native stimulation input view')
                bits, stamp, quality, sequence, epoch, effective, selected_ns, selected_quality, source = map(int, fields)
                yield replace(row, slot=endpoint.capture_slot, bits=effective, source_ns=selected_ns,
                              source_seq=sequence, epoch=epoch, quality=selected_quality, type=endpoint.kind,
                              input_origin=InputOrigin(bits, stamp, quality, source, effective,
                                                       selected_ns, selected_quality))
