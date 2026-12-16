"""Local control of a trusted Host build through its native dispatch process."""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import file_digest, sha256
import json
from pathlib import Path
from select import select
from struct import pack
import subprocess
from uuid import uuid4

from core.admission.resources import RESOURCES, evaluate
from core.catalog.catalog import Catalog, canonical_bytes, dbc_source_key
from core.config_compiler.runtime_bindings import compile_task_bindings
from core.datasets.revision import Dataset
from engineering.common.deployment_review import read_manifest
from engineering.sysadmin.rx_profile import DEFAULT_RX_SIGNALS, MAX_RX_SIGNALS, route_frame, validate_rx_profile
from services.mdf.committed import Observation


class ProjectProcess:
    def __init__(self, process, catalog, gain, boot, configuration, logging, period):
        self.process, self.catalog, self.gain = process, catalog, gain
        self.boot, self.configuration, self.logging, self.period = boot, configuration, logging, period
        self.bindings = []
        self.input_slots = {row['object_id']: row['token'] & 0xFFFF
                            for row in configuration['bindings']['bindings'] if row['readable']}
        self.record_outputs = {row['object_id']: row['token'] & 0xFFFF
                               for row in configuration['bindings']['bindings'] if row['writable']}
        if 'extra_rx' in configuration:
            self.record_outputs.update(self.input_slots)

    def reply(self):
        if not select([self.process.stdout], [], [], 5)[0]:
            raise RuntimeError('Native project reply timed out')
        reply = self.process.stdout.readline(4096)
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

    def sample(self, bus, identifier, payload, flags=0):
        wire_flags = f'{flags} ' if 'rx_profile' in self.configuration else ''
        result = self.request(f'sample {bus} {identifier} {wire_flags}{payload.hex() if payload is not None else "-"}')
        if not result.startswith('data '):
            raise RuntimeError('Native project sampling rejected')
        output, *inputs = map(Observation.from_native_line, result[5:].split('|'))
        if sorted(row.slot for row in inputs) != sorted(self.input_slots.values()):
            raise RuntimeError('Native project input snapshot differs from admitted bindings')
        return output, inputs

    def receive(self, bus, identifier, payload, flags, stamp):
        if self.request(f'rx {bus} {identifier} {flags} {stamp} {payload.hex()}') != 'rx 0':
            raise RuntimeError('Native project RX rejected')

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


def check_project_profile(manifest):
    if (manifest.hardware != 'SN01-HOST-LOCAL' or manifest.abi != (1, 1)
            or len(manifest.components) != 1 or manifest.components[0][0] not in {'RT_A', 'RT_B'}
            or len(manifest.components[0][2]) != 1):
        raise ValueError('Expected a local Host project bundle')


@dataclass(frozen=True)
class ProjectConfiguration:
    catalog: Catalog
    dataset: Dataset
    gain: str
    descriptor: dict
    logging: dict
    period: int


def inspect_project_bundle(manifest, directory):
    """Check declared metadata from hash-verified files, without executing code."""
    check_project_profile(manifest)
    target, firmware, (descriptor,) = manifest.components[0]
    catalog = Catalog.load((directory / manifest.catalog).read_bytes(), 1)
    dataset = Dataset.load(catalog, (directory / manifest.dataset).read_bytes(), manifest.dataset)
    descriptors = {row['name']: row for row in json.loads(catalog.export())['objects']}
    configuration = json.loads((directory / descriptor).read_bytes())
    extra = configuration.get('extra_rx', [])
    profile = configuration.get('rx_profile')
    limit = DEFAULT_RX_SIGNALS if profile is None else validate_rx_profile(profile)['signal_limit']
    if not isinstance(extra, list) or len(extra) >= limit:
        raise ValueError('Too many Host RX routes')
    routes = [configuration['rx_route'], *extra]
    input_names = ['CAN.Input', *(f'CAN.Input{index}' for index in range(2, len(routes) + 1))]
    if set(descriptors) != {*input_names, 'App.Output', 'App.Gain'} or any(
            row['type']['kind'] != 'f64' for row in descriptors.values()):
        raise ValueError('Host project requires the admitted CAN inputs, output and scalar gain')
    objects = {name: row['object_id'] for name, row in descriptors.items()}
    gain = objects['App.Gain']
    logging = json.loads((directory / manifest.logging).read_bytes())
    resources = json.loads((directory / manifest.resources).read_bytes())
    capacities = dict.fromkeys(RESOURCES, 0)
    capacities.update(stack_bytes=4096, signal_store_bytes=(MAX_RX_SIGNALS + 2) * 64, recording_queue_bytes=8192,
                      measurement_slots=MAX_RX_SIGNALS + 1, telemetry_slots=MAX_RX_SIGNALS + 1, calibration_bank_bytes=64)
    admission = evaluate({'capacity': capacities, 'mandatory_system': dict.fromkeys(RESOURCES, 0),
                          'core_budget_ppm': dict.fromkeys(map(str, range(4)), 1_000_000)}, resources)
    if not admission['admitted']:
        raise ValueError(f'Host project resource admission failed: {admission["rejections"]}')
    task, = resources['tasks']
    period = task['period_ns']
    bindings = compile_task_bindings(catalog, 1, 1, 'App', inputs=[objects[name] for name in input_names],
                                     outputs=[objects['App.Output']], parameters=[gain])
    if (configuration['schema'] != 1 or configuration['firmware'] != 'sha256:' + firmware
            or configuration['can_tx'] is not False or canonical_bytes(configuration['bindings']) != bindings
            or task['id'] != 'App' or target != ('RT_A' if int(task['core']) < 2 else 'RT_B')
            or not 1_000 <= period <= 10_000_000_000):
        raise ValueError('Host project descriptor does not match the admitted profile')
    sources = set()
    for name, route in zip(input_names, routes):
        definition = {key: value for key, value in route.items() if key not in {'status', 'draft_sha256'}}
        if (route['role'] != 'RX' or type(route['bus']) is not int or not 0 <= route['bus'] < 4
                or route['draft_sha256'] != sha256(canonical_bytes(definition)).hexdigest()):
            raise ValueError('Host project CAN route is outside its admitted profile')
        mux_role = route['field']['role']
        mux = int(mux_role[1:]) if mux_role else None
        frame = route_frame(route)
        expected_source = dbc_source_key(str(route['bus']), frame.extended, frame.identifier,
                                         route['message'], route['signal'], mux)
        if (route['source_key'] != expected_source or descriptors[name]['source_key'] != expected_source
                or expected_source in sources):
            raise ValueError('Host project CAN route differs from its Catalog source')
        sources.add(expected_source)
    return ProjectConfiguration(catalog, dataset, gain, configuration, logging, period)


@contextmanager
def open_local_project(manifest_path):
    """Run an explicitly selected local build. Callers must trust its source."""
    manifest_path = Path(manifest_path).resolve()
    _, manifest = read_manifest(manifest_path)
    check_project_profile(manifest)
    directory = manifest_path.parent
    _, firmware, _ = manifest.components[0]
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
    project = inspect_project_bundle(manifest, directory)
    boot = uuid4().hex
    with subprocess.Popen([executable, '--stream', boot], cwd=directory, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        runtime = ProjectProcess(process, project.catalog, project.gain, boot,
                                 project.descriptor, project.logging, project.period)
        try:
            if runtime.reply() != 'ready' or runtime.revision() != project.dataset.identity:
                raise RuntimeError('Native Host project startup verification failed')
            yield runtime, project.dataset
            process.stdin.write('quit\n')
            process.stdin.flush()
            if process.wait(timeout=5):
                raise RuntimeError('Native Host project shutdown failed')
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
