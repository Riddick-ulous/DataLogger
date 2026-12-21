"""Existing ICD-09 coordinator adapter for explicitly provisioned authored SIL bundles."""
from contextlib import ExitStack
from hashlib import file_digest
import json
from pathlib import Path
from uuid import uuid4

from engineering.sysadmin.project_process import verify_local_project
from services.deployment.native import NativePublication
from services.mdf.native_segments import persist
from simulation.virtual_ecu.authored_nodes import open_authored_node


class AuthoredDeployment:
    """Replace both local participants at a quiescent test-driver boundary.

    The runtime's deployment generation is separate from task generation
    within a boot. A replacement begins with fresh boot-scoped task state.
    """

    def __init__(self, trusted, *, anchor_ns, probe, receipt_path=None):
        self.trusted = dict(trusted)
        self.anchor_ns, self.probe = anchor_ns, probe
        self.receipt_path = receipt_path
        self._incarnation = uuid4().hex
        self._owners = ExitStack()
        self.participants = {}
        self.current = None
        self.receipt = None
        self.verified_generation = None

    def close(self):
        self.participants.clear()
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
        if generation != (1 if self.current is None else self.current[1] + 1):
            raise ValueError('Prepared authored generation is obsolete')
        receipt = {
            'deployment': manifest.identity,
            'supervisor': self._incarnation,
            'generation': generation,
            'manifest_sha256': file_digest_from_path(path),
            'boots': {str(node): uuid4().hex for node in (1, 2)},
            'artifacts': {target: digest for target, digest, _ in manifest.components},
        }
        if self.receipt_path is not None:
            persist(self.receipt_path, json.dumps(receipt, sort_keys=True).encode())
        self.close()
        self.current, self.receipt = (manifest, generation), receipt
        for node in (1, 2):
            self.participants[node] = self._owners.enter_context(
                open_authored_node(path, node, self.receipt['boots'][str(node)], self.anchor_ns,
                                   deployment_generation=generation, expected_manifest=manifest))
        self.probe(self.participants, project, manifest)

    def verify(self, manifest):
        self.verified_generation = None
        rows = self._fresh_publications(manifest)
        if rows is None:
            return False
        self.verified_generation = self.current[1]
        return True

    def _fresh_publications(self, manifest):
        if self.current is None or manifest != self.current[0] or set(self.participants) != {1, 2}:
            return None
        path, project, _ = self.check_candidate(manifest)
        generation = self.current[1]
        try:
            receipt = (json.loads(self.receipt_path.read_bytes())
                       if self.receipt_path is not None else self.receipt)
            if receipt != self.receipt or receipt['manifest_sha256'] != file_digest_from_path(path):
                return None
            expected = {(item['node'], item['task']) for item in project.descriptor['placement']['participants']}
            rows = []
            for node, participant in self.participants.items():
                target = 'RT_A' if node == 1 else 'RT_B'
                if (participant.process.poll() is not None
                        or participant.boot != receipt['boots'][str(node)]
                        or participant.deployment_generation() != generation
                        or participant.revision() != project.dataset.identity
                        or file_digest_from_path(Path(f'/proc/{participant.process.pid}/exe'))
                        != receipt['artifacts'][target]):
                    return None
                rows.extend(participant.publication_snapshot())
        except (OSError, RuntimeError, ValueError):
            return None
        if ({(row.node, row.task) for row in rows if row.quality & 1} != expected
                or any(row.parameter_revision.hex() != project.dataset.identity for row in rows)):
            return None
        return rows

    def operating_state(self):
        live = sum(item.process.poll() is None for item in self.participants.values())
        return {'local': 'RUNNING', 'aggregate': ('READY', 'DEGRADED', 'RUNNING')[live]}

    def readback(self):
        rows = self._fresh_publications(self.current[0]) if self.current else None
        if rows is None:
            raise RuntimeError('Authored native deployment readback is incomplete')
        return self.current[0].identity, NativePublication(
            self.current[1],
            tuple({'node': row.node, 'task': row.task, 'boot': row.boot.hex(), 'commit': row.commit,
                   'bits': row.bits, 'dataset': row.parameter_revision.hex()} for row in rows))


def file_digest_from_path(path):
    with Path(path).open('rb') as binary:
        return file_digest(binary, 'sha256').hexdigest()


def serve_authored_owner(pipe, runtime):
    """Serve the trusted host harness over an inherited private control pipe."""
    prepared = None
    with pipe:
        while True:
            try:
                request, operation, payload = pipe.recv()
            except EOFError:
                return
            try:
                if operation == 'prepare':
                    prepared = runtime.prepare(payload)
                    result = None
                elif operation == 'activate' and prepared and prepared[0] == payload:
                    candidate, prepared = prepared, None
                    runtime.activate_at_boundary(candidate)
                    result = None
                elif operation == 'verify':
                    result = runtime.verified_generation if runtime.verify(payload) else None
                elif operation == 'candidate':
                    runtime.check_candidate(payload)
                    result = None
                elif operation == 'incarnation':
                    result = runtime.incarnation()
                elif operation == 'status':
                    result = runtime.operating_state()
                elif operation == 'readback':
                    result = runtime.readback()
                else:
                    raise ValueError('Unsupported authored owner operation')
                pipe.send((request, None, result))
            except (OSError, ValueError, RuntimeError) as error:
                pipe.send((request, type(error).__name__, str(error)))


class AuthoredOwnerPipe:
    """System-side adapter. The supervisor and its native participants outlive it."""

    def __init__(self, pipe):
        self.pipe = pipe
        self.verified_generation = None

    def _request(self, operation, payload=None):
        request = uuid4().hex
        self.pipe.send((request, operation, payload))
        # One reply can be pending from a terminated System owner.
        for _ in range(2):
            if not self.pipe.poll(10):
                break
            response, error, result = self.pipe.recv()
            if response == request:
                if error:
                    exception = ValueError if error == 'ValueError' else RuntimeError
                    raise exception(result)
                return result
        raise RuntimeError('Authored participant reply unavailable after reconnect')

    def check_candidate(self, manifest):
        self._request('candidate', manifest)

    def prepare(self, manifest):
        self._request('prepare', manifest)
        return manifest

    def activate_at_boundary(self, manifest):
        self._request('activate', manifest)

    def verify(self, manifest):
        self.verified_generation = self._request('verify', manifest)
        return self.verified_generation is not None

    def incarnation(self):
        return self._request('incarnation')

    def operating_state(self):
        return self._request('status')

    def readback(self):
        return self._request('readback')
