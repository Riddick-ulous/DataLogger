"""Existing ICD-09 coordinator adapter for explicitly provisioned authored SIL bundles."""
from contextlib import ExitStack
from hashlib import file_digest
from pathlib import Path
from uuid import uuid4

from engineering.sysadmin.project_process import verify_local_project
from services.deployment.native import NativePublication
from simulation.virtual_ecu.authored_nodes import open_authored_node


class AuthoredDeployment:
    """Replace both local participants at a quiescent test-driver boundary.

    The runtime's deployment generation is separate from task generation
    within a boot. A replacement begins with fresh boot-scoped task state.
    """

    def __init__(self, trusted, *, anchor_ns, probe):
        self.trusted = dict(trusted)
        self.anchor_ns, self.probe = anchor_ns, probe
        self._incarnation = uuid4().hex
        self._owners = ExitStack()
        self.participants = {}
        self.current = None
        self.observed = ()
        self.verified_generation = None

    def close(self):
        self.participants.clear()
        self.observed = ()
        self._owners.close()

    def incarnation(self):
        return self._incarnation

    def check_candidate(self, manifest):
        if manifest.identity not in self.trusted:
            raise ValueError('Bundle is not provisioned for trusted authored execution')
        path = self.trusted[manifest.identity]
        admitted, project, executable = verify_local_project(path)
        if admitted != manifest or 'placement' not in project.descriptor:
            raise ValueError('Split authored bundle differs from its verified manifest')
        return path, project, executable

    def prepare(self, manifest):
        path, project, _ = self.check_candidate(manifest)
        generation = 1 if self.current is None else self.current[1] + 1
        if generation >= 1 << 32 or self.current and manifest == self.current[0]:
            raise ValueError('Candidate does not advance the admitted deployment')
        return manifest, generation, path, project

    def activate_at_boundary(self, prepared):
        manifest, generation, path, project = prepared
        self.close()
        self.current = manifest, generation
        for node in (1, 2):
            self.participants[node] = self._owners.enter_context(
                open_authored_node(path, node, uuid4().hex, self.anchor_ns,
                                   deployment_generation=generation, expected_manifest=manifest))
        self.observed = tuple(self.probe(self.participants, project, manifest))

    def verify(self, manifest):
        self.verified_generation = None
        if self.current is None or manifest != self.current[0] or set(self.participants) != {1, 2}:
            return False
        _, project, _ = self.check_candidate(manifest)
        expected = {(item['node'], item['task']) for item in project.descriptor['placement']['participants']}
        if {(row.node, row.task) for row in self.observed if row.quality & 1} != expected:
            return False
        generation = self.current[1]
        for participant in self.participants.values():
            if participant.process.poll() is not None:
                return False
            executable = Path(f'/proc/{participant.process.pid}/exe')
            with executable.open('rb') as binary:
                if file_digest(binary, 'sha256').hexdigest() != manifest.components[0][1]:
                    return False
            if (participant.deployment_generation() != generation
                    or participant.revision() != project.dataset.identity):
                return False
        if any(row.boot.hex() != self.participants[row.node].boot
               or row.parameter_revision.hex() != project.dataset.identity for row in self.observed):
            return False
        self.verified_generation = generation
        return True

    def operating_state(self):
        live = sum(item.process.poll() is None for item in self.participants.values())
        return {'local': 'RUNNING', 'aggregate': ('READY', 'DEGRADED', 'RUNNING')[live]}

    def readback(self):
        if self.current is None or not self.verify(self.current[0]):
            raise RuntimeError('Authored native deployment readback is incomplete')
        return self.current[0].identity, NativePublication(
            self.verified_generation,
            tuple({'node': row.node, 'task': row.task, 'boot': row.boot.hex(), 'commit': row.commit,
                   'bits': row.bits, 'dataset': row.parameter_revision.hex()}
                  for row in self.observed))
