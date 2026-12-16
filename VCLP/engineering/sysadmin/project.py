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
from engineering.sysadmin.application_profile import (APPLICATION_FIELDS, OPTIONAL_APPLICATION_FIELDS, admit_resources,
                                                      output_type, source_file, task_profiles, validate_applications)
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
    source = source_file(project.parent, spec['source'])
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
    authored = spec.get('applications', [])
    if not isinstance(authored, list) or any(
            not isinstance(app, dict) or not APPLICATION_FIELDS | {'source'} <= app.keys()
            <= APPLICATION_FIELDS | OPTIONAL_APPLICATION_FIELDS | {'source'} for app in authored):
        raise ValueError('Application entries require source, inputs, output and task resources')
    applications = [{key: value for key, value in app.items() if key != 'source'} for app in authored]
    validate_applications(applications, period, spec['core'], inputs)
    application_sources = [source_file(project.parent, app['source']) for app in authored]
    auxiliaries = [f'AUX_{index}' for index in range(1, len(applications) + 1)]
    ids = {key: str(uuid5(namespace, name)) for key, name in
           (*zip(inputs, (route['source_key'] for route in routes)), ('OUTPUT', 'output'), ('GAIN', 'gain'),
            *((key, key.lower()) for key in auxiliaries))}
    scalar = {'kind': 'f64', 'allow_nan': False, 'allow_inf': False}
    selected = [('INPUT', 'CAN.Input', 'CAN', 'signal', routes[0]['source_key'], ['measurable', 'loggable'])]
    selected.extend((key, f'CAN.Input{index}', 'CAN', 'signal', route['source_key'], ['measurable', 'loggable'])
                    for index, (key, route) in enumerate(zip(inputs[1:], routes[1:]), 2))
    selected.extend((('OUTPUT', 'App.Output', 'App', 'signal', f'{namespace}:output', ['measurable', 'loggable']),
                     ('GAIN', 'App.Gain', 'App', 'parameter', f'{namespace}:gain', ['calibratable'])))
    selected.extend((key, app['output'], f'App{index}', 'signal', f'{namespace}:{key.lower()}',
                     ['measurable', 'loggable'])
                    for index, (key, app) in enumerate(zip(auxiliaries, applications), 1))
    declared_types = {key: output_type(app) for key, app in zip(auxiliaries, applications)}
    catalog = Catalog([
        {'object_id': ids[key], 'name': name, 'owner': owner, 'unit': '1', 'dimension': 'scalar',
         'type': declared_types.get(key, scalar), 'kind': kind, 'source_key': source_key, 'capabilities': capabilities}
        for key, name, owner, kind, source_key, capabilities in selected
    ], {'1': 'scalar'}, 1)
    dataset = Dataset.create(catalog, {ids['GAIN']: spec['gain']})
    bindings = compile_task_bindings(catalog, 1, 1, 'App', inputs=[ids[key] for key in inputs],
                                     outputs=[ids['OUTPUT']], parameters=[ids['GAIN']])
    output_names = ['OUTPUT', *inputs, *auxiliaries]
    log_channels = spec.get('log_channels', output_names)
    if not isinstance(log_channels, list) or any(
            not isinstance(key, str) or key not in output_names for key in log_channels):
        raise ValueError('Logging selection requires generated INPUT or output tokens')
    logging = {'schema': 1, 'generation': 1, 'selections': [
        {'object_id': ids[key], 'mode': 'periodic', 'interval_ns': spec['log_interval_ns']}
        for key in log_channels]}
    LoggingTable.compile(logging, catalog, channel_limit=16, rate_limit=256)
    demand = dict.fromkeys(RESOURCES, 0)
    demand.update(stack_bytes=4096 * (1 + len(applications)), signal_store_bytes=len(ids) * 64,
                  recording_queue_bytes=8192, measurement_slots=len(output_names),
                  telemetry_slots=len(output_names), calibration_bank_bytes=64)
    resources = {'resources': demand, 'tasks': task_profiles(spec['core'], period, budget, applications)}
    admit_resources(resources)
    directory = Path(mkdtemp(prefix='host-build-', dir=project.parent))
    tokens = {name: 65536 | catalog.handle(identity).index for name, identity in ids.items()}
    (directory / 'project_tokens.h').write_text('#pragma once\n' + ''.join(
        f'#define PROJECT_{name} {token}u\n' for name, token in tokens.items()))
    def cpp_bindings(name, definition):
        by_slot = {row['token'] & 65535: row for row in definition['bindings']}
        rendered = []
        for slot in range(len(ids)):
            row = by_slot.get(slot)
            rendered.append('{}' if row is None else '{' + ','.join(str(row[key]).lower() for key in
                            ('token', 'type', 'readable', 'writable', 'allow_nan', 'allow_inf', 'parameter')) + '}')
        return 'inline constexpr Binding ' + name + '[]{\n' + ',\n'.join(rendered) + '};\n'

    aux_artifacts, aux_definitions, aux_specs, aux_links = [], [], [], []
    for index, (app, aux) in enumerate(zip(applications, auxiliaries), 1):
        tag = index + 1
        definition = json.loads(compile_task_bindings(
            catalog, 1, tag, f'App{index}', inputs=[ids[key] for key in app['inputs']], outputs=[ids[aux]]))
        aux_artifacts.append(app | {'bindings': definition})
        include = directory / f'app{index}'
        include.mkdir()
        (include / 'project_tokens.h').write_text('#pragma once\n' +
            f'#define PROJECT_TASK_ID {9 + index}u\n' +
            ''.join(f'#define PROJECT_{key} {(tag << 16) | catalog.handle(ids[key]).index}u\n'
                    for key in [*app['inputs'], aux]))
        symbol = f'project_application_{index}'
        aux_definitions.append(f'extern "C" const vclp_app_desc_v1_t* {symbol}(void);\n' +
                               cpp_bindings(f'project_app_{index}_bindings', definition))
        slot = catalog.handle(ids[aux]).index
        code = next(row['type'] for row in definition['bindings'] if row['writable'])
        aux_specs.append(f'{{{symbol},project_app_{index}_bindings,{tag},{slot},{9 + index},{code},'
                         f'{app["core"]},{app["period_ns"]}ULL}}')
        app_source = application_sources[index - 1]
        compiler, standard = ('cc', '-std=c11') if app_source.suffix == '.c' else ('c++', '-std=c++20')
        obj = f'app{index}.o'
        _run([compiler, standard, '-I', str(include), '-I', str(ROOT / 'contracts/abi'),
              f'-Dvclp_get_app_v1={symbol}', '-c', str(app_source), '-o', obj], directory)
        aux_links.append(obj)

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
        'using vclp::runtime::Binding;\n' + cpp_bindings('project_bindings', json.loads(bindings)) +
        ''.join(aux_definitions) + f'inline constexpr std::array<ProjectAppSpec,{len(aux_specs)}> project_aux_specs{{{{' +
        ','.join(aux_specs) + '}};\n' +
        'inline constexpr unsigned project_input_slots[]{' +
        ','.join(str(tokens[key] & 65535) for key in inputs) + '};\n' +
        f'inline constexpr unsigned project_store_slots={len(ids)};\n' +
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
          str(Path(__file__).with_name('project_runner.cpp')), 'app.o', *aux_links, '-o', 'project-host'], directory)

    # Same digest-named layout as SysAdmin's bundle transfer. Artifact
    # integrity is checked here. Device-specific admission remains separate.
    def artifact(data):
        digest = sha256(data).hexdigest()
        (directory / digest).write_bytes(data)
        return 'sha256:' + digest

    firmware = artifact((directory / 'project-host').read_bytes())
    configuration = canonical_bytes({'schema': 1, 'firmware': firmware, 'can_tx': False,
                                     'rx_profile': profile, 'independent_rx': True, 'applications': aux_artifacts, 'rx_route': routes[0], 'extra_rx': routes[1:], 'bindings': json.loads(bindings)})
    (directory / 'project-config.json').write_bytes(configuration)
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
