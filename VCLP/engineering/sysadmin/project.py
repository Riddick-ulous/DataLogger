"""Single-task passive Host project builder using existing VCLP compilers."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import mkdtemp
from uuid import UUID, uuid4, uuid5

from core.admission.resources import RESOURCES
from core.catalog.catalog import Catalog, canonical_bytes
from core.config_compiler.runtime_bindings import compile_task_bindings
from core.datasets.revision import Dataset
from engineering.sysadmin.can_routes import preview_route
from engineering.sysadmin.rx_profile import DEFAULT_RX_SIGNALS, route_frame, route_key, validate_rx_profile
from services.deployment.manifest import DeploymentManifest
from services.logging.plan import LoggingTable

ROOT = Path(__file__).resolve().parents[2]


def create(directory):
    # Reuse the legacy new_project idea of explicit project creation and a
    # local source template (MCU_Sim 0d14dcf), with a VCLP-only schema.
    directory = Path(directory)
    if any(directory.iterdir()):
        raise ValueError("Choose an empty project directory")
    with (directory / 'project.json').open('x') as stream:
        json.dump({'schema': 1, 'project': str(uuid4()), 'source': 'app.c',
                   'dbc': '', 'bus': 0, 'message': '', 'signal': '',
                   'core': 0, 'period_ns': 10_000_000, 'execution_budget_ns': 100_000, 'gain': 1.0,
                   'log_interval_ns': 50_000_000}, stream, indent=2)
        stream.write('\n')
    with (directory / 'app.c').open('x') as stream:
        stream.write(Path(__file__).with_name('project_app.c').read_text())
    return directory / 'project.json'


def _run(arguments, directory):
    result = subprocess.run(arguments, cwd=directory, text=True, capture_output=True, timeout=90)
    if result.returncode:
        raise ValueError(f"{arguments[0]} failed ({result.returncode})\n{result.stderr[-12000:]}")
    return result.stdout


def build(project):
    project = Path(project).resolve()
    spec = json.loads(project.read_text())
    if spec['schema'] != 1 or type(spec['core']) is not int or not 0 <= spec['core'] < 4:
        raise ValueError('Expected schema 1 and User Core 0–3')
    period = spec['period_ns']
    if type(period) is not int or not 1_000 <= period <= 10_000_000_000:
        raise ValueError('Invalid Host task period in nanoseconds')
    budget = spec['execution_budget_ns']
    if type(budget) is not int or not 1 <= budget <= period:
        raise ValueError('Declared execution budget must fit within the task period')
    source = (project.parent / spec['source']).resolve()
    if not source.is_relative_to(project.parent) or source.suffix not in {'.c', '.cpp', '.cc'}:
        raise ValueError('Choose a C or C++ source inside the project directory')
    profile = validate_rx_profile({
        'signal_limit': DEFAULT_RX_SIGNALS, 'max_age_ns': period, 'invalidate_stale': False,
    } | spec.get('rx_profile', {}))
    keys = {'dbc', 'bus', 'message', 'signal'}
    primary = {key: spec[key] for key in keys} | {'fd': spec.get('fd')}
    extra = spec.get('extra_rx', [])
    if not isinstance(extra, list) or len(extra) >= profile['signal_limit'] or any(
            not isinstance(item, dict) or not keys <= item.keys() <= keys | {'fd'} for item in extra):
        raise ValueError('DBC RX selections exceed the declared Host signal budget')
    routes = [preview_route(project.parent / item['dbc'], item['bus'], item['message'], item['signal'], 'RX',
                            fd=item.get('fd')) for item in [primary, *extra]]
    if len({route['source_key'] for route in routes}) != len(routes):
        raise ValueError('Duplicate DBC RX selection')
    namespace = UUID(spec['project'])
    inputs = ['INPUT', *(f'INPUT_{index}' for index in range(2, len(routes) + 1))]
    ids = {key: str(uuid5(namespace, name)) for key, name in
           (*zip(inputs, (route['source_key'] for route in routes)), ('OUTPUT', 'output'), ('GAIN', 'gain'))}
    scalar = {'kind': 'f64', 'allow_nan': False, 'allow_inf': False}
    selected = [('INPUT', 'CAN.Input', 'CAN', 'signal', routes[0]['source_key'], ['measurable', 'loggable'])]
    selected.extend((key, f'CAN.Input{index}', 'CAN', 'signal', route['source_key'], ['measurable', 'loggable'])
                    for index, (key, route) in enumerate(zip(inputs[1:], routes[1:]), 2))
    selected.extend((('OUTPUT', 'App.Output', 'App', 'signal', f'{namespace}:output', ['measurable', 'loggable']),
                     ('GAIN', 'App.Gain', 'App', 'parameter', f'{namespace}:gain', ['calibratable'])))
    catalog = Catalog([
        {'object_id': ids[key], 'name': name, 'owner': owner, 'unit': '1', 'dimension': 'scalar',
         'type': scalar, 'kind': kind, 'source_key': source_key, 'capabilities': capabilities}
        for key, name, owner, kind, source_key, capabilities in selected
    ], {'1': 'scalar'}, 1)
    dataset = Dataset.create(catalog, {ids['GAIN']: spec['gain']})
    bindings = compile_task_bindings(catalog, 1, 1, 'App', inputs=[ids[key] for key in inputs],
                                     outputs=[ids['OUTPUT']], parameters=[ids['GAIN']])
    log_channels = spec.get('log_channels', ['OUTPUT', *inputs])
    if not isinstance(log_channels, list) or any(
            not isinstance(key, str) or key not in ('OUTPUT', *inputs) for key in log_channels):
        raise ValueError('Logging selection requires OUTPUT or generated INPUT tokens')
    logging = {'schema': 1, 'generation': 1, 'selections': [
        {'object_id': ids[key], 'mode': 'periodic', 'interval_ns': spec['log_interval_ns']}
        for key in log_channels]}
    LoggingTable.compile(logging, catalog)
    directory = Path(mkdtemp(prefix='host-build-', dir=project.parent))
    tokens = {name: 65536 | catalog.handle(identity).index for name, identity in ids.items()}
    (directory / 'project_tokens.h').write_text('#pragma once\n' + ''.join(
        f'#define PROJECT_{name} {token}u\n' for name, token in tokens.items()))
    rows = json.loads(bindings)['bindings']

    def cpp_field(field):
        return 'vclp::can::Field{' + ','.join(str(field[key]).lower()
                                             for key in ('start', 'width', 'motorola', 'signed')) + '}'

    grouped = {}
    for key, route in zip(inputs, routes):
        frame = route_frame(route)
        field = route['field']
        selector = cpp_field(route['selector']) if route['selector'] else 'std::nullopt'
        mux = int(field['role'][1:]) if field['role'] else 'std::nullopt'
        signal = (f'vclp::can::Signal{{{tokens[key] & 65535},{cpp_field(field)},'
                  f'{field["factor"]!r},{field["offset"]!r},{mux}}}')
        grouped.setdefault((*route_key(route['bus'], frame), len(frame.payload), selector), []).append(signal)

    route_code = [
        f'routes.emplace_back(store,1,1,{bus},{identifier},{str(extended).lower()},'
        f'{selector},std::vector<vclp::can::Signal>{{{",".join(signals)}}});\n'
        for (bus, identifier, extended, _fd, _dlc, _length, selector), signals in grouped.items()
    ]
    wire_code = [f'{{{length},{str(fd).lower()}}}' for _, _, _, fd, _, length, _ in grouped]
    first = route_frame(routes[0])
    flags = int(first.extended) | (4 if first.fd else 0)

    (directory / 'project_bindings.hpp').write_text(
        'using vclp::runtime::Binding;\ninline constexpr Binding project_bindings[]{\n' +
        ',\n'.join('{' + ','.join(str(row[key]).lower() for key in
                        ('token', 'type', 'readable', 'writable', 'allow_nan', 'allow_inf', 'parameter')) + '}'
                   for row in rows) + '};\n' +
        'inline constexpr unsigned project_input_slots[]{' +
        ','.join(str(tokens[key] & 65535) for key in inputs) + '};\n' +
        f'inline constexpr unsigned output_slot={tokens["OUTPUT"] & 65535},'
        f' gain_token={tokens["GAIN"]}, project_core={spec["core"]};\n' +
        f'inline constexpr uint64_t project_period_ns={period}ULL;\n' +
        f'inline constexpr unsigned project_rx_id={routes[0]["identifier"]}, project_bus={routes[0]["bus"]};\n' +
        f'inline constexpr unsigned project_rx_flags={flags};\n' +
        f'inline constexpr uint64_t project_max_age_ns={profile["max_age_ns"]}ULL;\n' +
        f'inline constexpr bool project_invalidate_stale={str(profile["invalidate_stale"]).lower()};\n' +
        'inline constexpr struct ProjectRxWire { unsigned length; bool fd; } project_wires[]{' +
        ','.join(wire_code) + '};\n' +
        'inline void bind_project_routes(vclp::signal_store::Store& store, std::vector<vclp::can::RxRoute>& routes) {\n' +
        ''.join(route_code) + '}\n' +
        f'inline constexpr double project_gain={float(spec["gain"])!r};\n' +
        'inline constexpr vclp::runtime::ParameterRevision project_revision{' +
        ','.join(map(str, bytes.fromhex(dataset.identity))) + '};\n')
    includes = ['-I', str(ROOT), '-I', str(ROOT / 'contracts/abi'), '-I', str(directory)]
    compiler, standard = ('cc', '-std=c11') if source.suffix == '.c' else ('c++', '-std=c++20')
    _run([compiler, standard, *includes, '-c', str(source), '-o', 'app.o'], directory)
    _run(['c++', '-std=c++20', '-pthread', *includes, str(ROOT / 'core/runtime/host.cpp'),
          str(Path(__file__).with_name('project_runner.cpp')), 'app.o', '-o', 'project-host'], directory)

    # Same digest-named layout as SysAdmin's bundle transfer. Artifact
    # integrity is checked here. Device-specific admission remains separate.
    def artifact(data):
        digest = sha256(data).hexdigest()
        (directory / digest).write_bytes(data)
        return 'sha256:' + digest

    firmware = artifact((directory / 'project-host').read_bytes())
    configuration = canonical_bytes({'schema': 1, 'firmware': firmware, 'can_tx': False,
                                     'rx_profile': profile, 'independent_rx': True, 'rx_route': routes[0], 'extra_rx': routes[1:], 'bindings': json.loads(bindings)})
    (directory / 'project-config.json').write_bytes(configuration)
    demand = dict.fromkeys(RESOURCES, 0)
    demand.update(stack_bytes=4096, signal_store_bytes=len(ids) * 64, recording_queue_bytes=8192,
                  measurement_slots=len(inputs) + 1, telemetry_slots=len(inputs) + 1, calibration_bank_bytes=64)
    resources = {'resources': demand, 'tasks': [{'id': 'App', 'core': str(spec['core']),
                  'period_ns': period, 'execution_budget_ns': budget}]}
    definition = {'project_id': str(namespace), 'variant_id': str(uuid5(namespace, 'host-passive')),
                  'hardware_profile': 'SN01-HOST-LOCAL', 'abi': {'major': 1, 'minor': 1},
                  'catalog_hash': artifact(catalog.export()), 'dataset': artifact(dataset.serialized),
                  'logging': artifact(canonical_bytes(logging)), 'resources': artifact(canonical_bytes(resources)),
                  'components': {'RT_A' if spec['core'] < 2 else 'RT_B': {
                      'firmware': firmware, 'apps': [artifact(configuration)]}}}
    identity = sha256(canonical_bytes(definition)).hexdigest()
    raw = canonical_bytes(dict(definition, deployment_id='sha256:' + identity))
    manifest = DeploymentManifest.parse(raw)
    for digest in (*manifest.references(), manifest.catalog):
        if sha256((directory / digest).read_bytes()).hexdigest() != digest:
            raise ValueError('Generated bundle failed component verification')
    (directory / 'manifest.json').write_bytes(raw)
    return {'manifest': str(directory / 'manifest.json'), 'executable': str(directory / 'project-host'),
            'identity': manifest.identity, 'activation': 'Local Host only. Device admission is unavailable.'}


def smoke(executable, value):
    path = Path(executable).resolve()
    return float(_run([str(path), str(value)], path.parent))
