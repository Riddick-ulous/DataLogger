"""Local control of a trusted Host build through its native dispatch process."""
from contextlib import contextmanager
from hashlib import file_digest
import json
from pathlib import Path
from select import select
from struct import pack
import subprocess
from uuid import uuid4

from core.admission.resources import RESOURCES, evaluate
from core.catalog.catalog import Catalog
from core.datasets.revision import Dataset
from engineering.common.deployment_review import read_manifest
from services.mdf.committed import Observation


class ProjectProcess:
    def __init__(self, process, catalog, gain, boot, configuration, logging, period):
        self.process, self.catalog, self.gain = process, catalog, gain
        self.boot, self.configuration, self.logging, self.period = boot, configuration, logging, period
        self.bindings = []
        self.record_outputs = {row['object_id']: row['token'] & 0xFFFF
                               for row in configuration['bindings']['bindings'] if row['writable']}

    def reply(self):
        if not select([self.process.stdout], [], [], 5)[0]:
            raise RuntimeError('Native project reply timed out')
        reply = self.process.stdout.readline(1024)
        if not reply.endswith('\n'):
            raise RuntimeError('Native project reply incomplete')
        return reply.rstrip()

    def request(self, command):
        self.process.stdin.write(command + '\n')
        self.process.stdin.flush()
        return self.reply()

    def frame(self, payload):
        if not isinstance(payload, bytes) or len(payload) != 8:
            raise ValueError('Host project expects eight CAN payload bytes')
        result = self.request('frame ' + payload.hex())
        if not result.startswith('data '):
            raise ValueError(result)
        return Observation.from_native_line(result[5:])

    def revision(self):
        result = self.request('revision')
        if not result.startswith('revision '):
            raise RuntimeError('Native parameter revision unavailable')
        return result[9:]

    def _calibrate(self, command):
        if self.request(command) != 'cal 0':
            raise RuntimeError('Native project rejected calibration')

    def prepare(self, base, target):
        bits = int.from_bytes(pack('<d', target.read(self.gain)), 'little')
        self._calibrate(f'prepare {base} {target.identity} {bits}')

    def activate(self):
        self._calibrate('activate')

    def abort(self):
        self._calibrate('abort')


@contextmanager
def open_local_project(manifest_path):
    """Run an explicitly selected local build. Callers must trust its source."""
    manifest_path = Path(manifest_path).resolve()
    _, manifest = read_manifest(manifest_path)
    if manifest.hardware != 'SN01-HOST-LOCAL' or len(manifest.components) != 1:
        raise ValueError('Expected a local Host project bundle')
    directory = manifest_path.parent
    _, firmware, (descriptor,) = manifest.components[0]
    executable = directory / 'project-host'
    components = {digest: digest for digest in (*manifest.references(), manifest.catalog)}
    components[executable.name] = firmware
    for name, digest in components.items():
        path = directory / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Host project component unavailable: {name}')
        with path.open('rb') as stream:
            if file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError(f'Host project component failed verification: {name}')
    catalog = Catalog.load((directory / manifest.catalog).read_bytes(), 1)
    dataset = Dataset.load(catalog, (directory / manifest.dataset).read_bytes(), manifest.dataset)
    gain, = (row['object_id'] for row in json.loads(catalog.export())['objects'] if row['name'] == 'App.Gain')
    configuration = json.loads((directory / descriptor).read_bytes())
    logging = json.loads((directory / manifest.logging).read_bytes())
    resources = json.loads((directory / manifest.resources).read_bytes())
    capacities = dict.fromkeys(RESOURCES, 0)
    capacities.update(stack_bytes=4096, signal_store_bytes=192, recording_queue_bytes=8192,
                      measurement_slots=1, telemetry_slots=1, calibration_bank_bytes=64)
    admission = evaluate({'capacity': capacities, 'mandatory_system': dict.fromkeys(RESOURCES, 0),
                          'core_budget_ppm': dict.fromkeys(map(str, range(4)), 1_000_000)}, resources)
    if not admission['admitted']:
        raise ValueError(f'Host project resource admission failed: {admission["rejections"]}')
    task, = resources['tasks']
    period = task['period_ns']
    if (configuration['firmware'] != 'sha256:' + firmware or configuration['can_tx'] is not False
            or configuration['bindings']['catalog_sha256'] != catalog.sha256
            or manifest.abi != (1, 1) or not 1_000 <= period <= 10_000_000_000):
        raise ValueError('Host project descriptor does not match the admitted profile')
    boot = uuid4().hex
    with subprocess.Popen([executable, '--stream', boot], cwd=directory, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        runtime = ProjectProcess(process, catalog, gain, boot, configuration, logging, period)
        try:
            if runtime.reply() != 'ready' or runtime.revision() != dataset.identity:
                raise RuntimeError('Native Host project startup verification failed')
            yield runtime, dataset
            process.stdin.write('quit\n')
            process.stdin.flush()
            if process.wait(timeout=5):
                raise RuntimeError('Native Host project shutdown failed')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
