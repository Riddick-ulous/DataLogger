"""Passive Host project builder using existing VCLP compilers."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
from tempfile import mkdtemp
from uuid import UUID, uuid4, uuid5

from core.admission.resources import RESOURCES
from core.catalog.catalog import Catalog, canonical_bytes
from core.config_compiler.runtime_bindings import compile_task_bindings
from core.datasets.revision import Dataset
from contracts.wire.format import EXT, MAX_PAYLOAD
from engineering.sysadmin.application_profile import (
    APPLICATION_FIELDS, OPTIONAL_APPLICATION_FIELDS, admit_resources,
    extra_outputs, logging_limits, output_type, source_file, task_profiles, validate_applications,
)
from engineering.sysadmin.calibration_profile import BANK_BYTES, authored_parameters, parameter_words, structured_layouts
from engineering.sysadmin.can_routes import preview_route
from engineering.sysadmin.operation_profile import compile_operation
from engineering.sysadmin.rx_profile import DEFAULT_RX_SIGNALS, route_frame, route_key, validate_rx_profile
from engineering.sysadmin.streaming_profile import streaming_profile
from engineering.sysadmin.task_profile import task_bindings, task_resources
from engineering.sysadmin.tx_profile import TX_NATIVE_DEPTH, admit_routes, compile_routes, encoder_header
from services.deployment.manifest import DeploymentManifest
from services.logging.plan import LoggingTable, authored_queue_payload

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


def _compiler_identity(compiler):
    executable = shutil.which(compiler)
    if executable is None:
        raise ValueError(f'Host compiler is unavailable: {compiler}')
    result = subprocess.run([executable, '--version'], text=True, capture_output=True,
                            timeout=10, check=False)
    if result.returncode or not result.stdout.splitlines():
        raise ValueError(f'Could not identify Host compiler: {compiler}')
    return {'executable': str(Path(executable).resolve()),
            'version': result.stdout.splitlines()[0]}


def portable_placement(descriptor):
    """Describe RT placement and application edges using admitted bindings."""
    roots = [(0, 9, descriptor['primary_core'], descriptor['bindings']),
             *((index, 9 + index, app['core'], app['bindings'])
               for index, app in enumerate(descriptor['applications'], 1)),
             *((task['application'], task['id'], task['core'], task['bindings'])
               for task in descriptor.get('tasks', []))]
    participants = [{'application': app, 'task': task, 'core': core, 'node': 1 + core // 2}
                    for app, task, core, _ in roots]
    writers = {}
    for location, (_, _, _, definition) in zip(participants, roots):
        for binding in definition['bindings']:
            if not binding['writable']:
                continue
            identity = binding['object_id']
            if identity in writers:
                raise ValueError('Portable placement requires one writer per Catalog object')
            writers[identity] = location
    edges = []
    for destination, (_, _, _, definition) in zip(participants, roots):
        for binding in definition['bindings']:
            identity = binding['object_id']
            if not binding['readable'] or identity not in writers:
                continue
            source = writers[identity]
            if source['node'] != destination['node']:
                edges.append({'object_id': identity, 'type': binding['type'],
                              'source_task': source['task'], 'destination_task': destination['task']})
    return {'schema': 1, 'catalog_sha256': descriptor['bindings']['catalog_sha256'],
            'participants': participants, 'peer_edges': edges}


def peer_groups(placement, task_periods):
    """Admit one complete co-release group per direction and source cadence."""
    nodes = {item['task']: item['node'] for item in placement['participants']}
    groups = {}
    for edge in placement['peer_edges']:
        producer, consumer = edge['source_task'], edge['destination_task']
        key = nodes[producer], nodes[consumer], task_periods[producer]
        groups.setdefault(key, {})[edge['object_id']] = edge['type']
    if not groups or len(groups) > 16 or any(len(group) * EXT.size > MAX_PAYLOAD for group in groups.values()):
        raise ValueError('Split Host peer groups exceed the admitted transport profile')
    return [{'stream': stream, 'source': source, 'destination': destination,
             'period_ns': period, 'objects': objects}
            for stream, ((source, destination, period), objects) in enumerate(sorted(groups.items()), 1)]


def build(project, *, plan_only=False, distributed_plan=False, placement_plan=None,
          host_build_profile=None):
    """Compile one authored definition; optionally stop before the Host compiler."""
    if distributed_plan and not plan_only:
        raise ValueError('Distributed placement export requires plan_only')
    project = Path(project).resolve()
    spec = json.loads(project.read_text())
    build_profile = (spec.get('host_build_profile', 'debug') if host_build_profile is None
                     else host_build_profile)
    if build_profile not in ('debug', 'release'):
        raise ValueError('Host build profile must be debug or release')
    optimization_flags = ['-O0'] if build_profile == 'debug' else ['-O2']
    if spec['schema'] != 1 or type(spec['core']) is not int or not 0 <= spec['core'] < 4:
        raise ValueError('Expected schema 1 and User Core 0–3')
    period = spec['period_ns']
    if type(period) is not int or not 1_000 <= period <= 10_000_000_000:
        raise ValueError('Invalid Host task period in nanoseconds')
    budget = spec['execution_budget_ns']
    if type(budget) is not int or not 1 <= budget <= period:
        raise ValueError('Declared execution budget must fit within the task period')
    source = source_file(project.parent, spec['source'])
    active_cell = spec.get('active_cell', False)
    if type(active_cell) is not bool:
        raise ValueError('Active Cell admission must be Boolean')
    streaming = streaming_profile(spec.get('streaming', {}))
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
            <= APPLICATION_FIELDS | OPTIONAL_APPLICATION_FIELDS | {'source', 'parameters'} for app in authored):
        raise ValueError('Application entries require source, inputs, output and task resources')
    applications = [{key: value for key, value in app.items() if key not in {'source', 'parameters'}} for app in authored]
    primary_outputs = extra_outputs(spec.get('outputs', []))
    validate_applications(applications, period, spec['core'], inputs, primary_outputs,
                          distributed=distributed_plan or placement_plan is not None)
    output_groups = [primary_outputs, *(app.get('outputs', []) for app in applications)]
    application_sources = [source_file(project.parent, app['source']) for app in authored]
    auxiliaries = [f'AUX_{index}' for index in range(1, len(applications) + 1)]
    ids = {key: str(uuid5(namespace, name)) for key, name in
           (*zip(inputs, (route['source_key'] for route in routes)), ('OUTPUT', 'output'), ('GAIN', 'gain'),
            *((key, key.lower()) for key in auxiliaries),
            *((item['token'], 'output:' + item['token']) for group in output_groups for item in group))}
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
    for index, group in enumerate(output_groups):
        for item in group:
            key = item['token']
            selected.append((key, item['name'], f'App{index}' if index else 'App', 'signal',
                             f'{namespace}:output:{key}', ['measurable', 'loggable']))
            declared_types[key] = output_type({'output_type': item['kind']})
    primary_params = authored_parameters(namespace, spec.get('parameters', []))
    all_params = [authored_parameters(namespace, app.get('parameters', []), f'App{index}')
                  for index, app in enumerate(authored, 1)]
    for parameters, reserved in zip([primary_params, *all_params],
                                    [set(ids), *({*app['inputs'], aux, *(item['token'] for item in group)}
                                                 for app, aux, group in zip(applications, auxiliaries, output_groups[1:]))]):
        names = {token for token, _, _ in parameters}
        if len(names) != len(parameters) or names & reserved:
            raise ValueError('Duplicate or reserved authored parameter token')
    parameter_objects = [item for _, item, _ in [*primary_params, *sum(all_params, [])]]
    stimulated = spec.get('stimulation', [])
    if (not isinstance(stimulated, list) or len(stimulated) > 32
            or any(not isinstance(key, str) or key not in ids or key == 'GAIN' for key in stimulated)
            or len(set(stimulated)) != len(stimulated)):
        raise ValueError('Stimulation requires distinct admitted signal tokens')
    catalog = Catalog([
        {'object_id': ids[key], 'name': name, 'owner': owner, 'unit': '1', 'dimension': 'scalar',
         'type': declared_types.get(key, scalar), 'kind': kind, 'source_key': source_key,
         'capabilities': capabilities + (['override'] if key in stimulated else [])}
        for key, name, owner, kind, source_key, capabilities in selected
    ] + parameter_objects, {'1': 'scalar'}, 1)
    layouts = structured_layouts(parameter_objects)
    if active_cell and not layouts:
        raise ValueError('Active Cell requires a structured parameter binding')
    values = {item['object_id']: value for _, item, value in [*primary_params, *sum(all_params, [])]}
    dataset = Dataset.create(catalog, {ids['GAIN']: spec['gain'], **values})
    parameter_ids = [ids['GAIN'], *(item['object_id'] for _, item, _ in primary_params)]
    primary_tokens = ['OUTPUT', *(item['token'] for item in primary_outputs)]
    groups = [primary_tokens, *([aux, *(item['token'] for item in app.get('outputs', []))]
                                for aux, app in zip(auxiliaries, applications))]
    app_resources = task_profiles(spec['core'], period, budget, applications)
    declared_parameters = {'App': parameter_ids} | {
        f'App{index}': [obj['object_id'] for _, obj, _ in params]
        for index, params in enumerate(all_params, 1)
    }
    tasks, moved, tick = task_bindings(spec.get('tasks', []), catalog=catalog, signals=ids,
                                      inputs=inputs, applications=applications, outputs=groups,
                                      parameters=declared_parameters, layouts=layouts, resources=app_resources)
    primary_output_ids = [ids[key] for key in primary_tokens if key not in moved]
    bindings = compile_task_bindings(catalog, 1, 1, 'App', inputs=[ids[key] for key in inputs],
                                     outputs=primary_output_ids, parameters=parameter_ids,
                                     structured={key: layouts[key] for key in parameter_ids if key in layouts})
    output_names = ['OUTPUT', *inputs, *auxiliaries, *(item['token'] for group in output_groups for item in group)]
    log_channels = spec.get('log_channels', output_names)
    available = set(output_names)
    if not isinstance(log_channels, list) or any(
            not isinstance(key, str) or key not in available for key in log_channels):
        raise ValueError('Logging selection requires generated INPUT or output tokens')
    event_periods = {key: task['period_ns'] for task in tasks for key in task['outputs']}
    logging = {'schema': 1, 'generation': 1, 'selections': [
        {'object_id': ids[key], 'mode': 'source_event' if key in event_periods else 'periodic',
         'interval_ns': event_periods.get(key, spec['log_interval_ns'])}
        for key in log_channels]}
    log_limits = logging_limits(spec)
    LoggingTable.compile(logging, catalog, **log_limits)
    operation = compile_operation(spec.get('operation', {}), catalog, {key: ids[key] for key in output_names},
                                  active_cell=active_cell)
    demand = dict.fromkeys(RESOURCES, 0)
    demand.update(stack_bytes=4096 * (1 + len(applications) + len(tasks)), signal_store_bytes=(len(ids) + len(parameter_objects)) * 64,
                  recording_queue_bytes=authored_queue_payload(log_limits['channel_limit'], log_limits['rate_limit']), measurement_slots=len(output_names),
                  telemetry_slots=len(output_names),
                  calibration_bank_bytes=BANK_BYTES * sum(bool(params) for params in all_params) +
                  (BANK_BYTES if primary_params else 64) + BANK_BYTES * len(tasks))
    tx_tasks = {index + 9: (int(item['core']), item['period_ns']) for index, item in enumerate(app_resources)}
    tx_tasks.update({item['id']: (item['core'], item['period_ns']) for item in tasks})
    tx_routes = compile_routes(spec.get('tx', []), project.parent, tx_tasks)
    if tx_routes and not (distributed_plan or placement_plan is not None):
        raise ValueError('Native CAN TX requires the trusted split Host placement profile')
    demand['can_bits_per_second'] = admit_routes(tx_routes, tx_tasks)
    resources = {'resources': demand, 'tasks': app_resources + task_resources(tasks)}
    admit_resources(resources)
    directory = Path(mkdtemp(prefix='project-plan-' if plan_only else 'host-build-', dir=project.parent))
    tokens = {name: 65536 | catalog.handle(identity).index for name, identity in ids.items()}
    tokens.update({token: 65536 | catalog.handle(item['object_id']).index
                   for token, item, _ in primary_params})
    header = f'#pragma once\n#define PROJECT_LOOKUP_INSTANCE {int(active_cell)}u\n'
    if tx_routes:
        (directory / 'project_tx.h').write_text(encoder_header(tx_routes))
    (directory / 'project_tokens.h').write_text(header + ''.join(
        f'#define PROJECT_{name} {token}u\n' for name, token in tokens.items()))
    def cpp_bindings(name, definition):
        by_slot = {row['token'] & 65535: row for row in definition['bindings']}
        rendered = []
        for slot in range(len(ids) + len(parameter_objects)):
            row = by_slot.get(slot)
            if row is None:
                rendered.append('{}')
                continue
            fields = [str(row[key]).lower() for key in
                      ('token', 'type', 'readable', 'writable', 'allow_nan', 'allow_inf', 'parameter')]
            if layout := row.get('structured'):
                fields.extend(str(layout[key]).lower() for key in ('kind', 'max_x', 'max_y', 'full_copy', 'fixed'))
                fields.append('1' if active_cell else '0')
            rendered.append('{' + ','.join(fields) + '}')
        return 'inline constexpr Binding ' + name + '[]{\n' + ',\n'.join(rendered) + '};\n'

    def cpp_parameters(name, definition):
        declarations, entries = [], []
        for binding in definition['bindings']:
            if not binding['parameter']:
                continue
            token = binding['token']
            words = parameter_words(catalog, dataset, binding)
            if 'structured' in binding:
                label = f'{name}_{token}'
                declarations.append(f'inline constexpr std::uint64_t {label}[]{{' +
                                    ','.join(f'{word}ULL' for word in words) + '};\n')
                entries.append(f'{{{token},10,0,{label}}}')
            else:
                entries.append(f'{{{token},10,{words[0]}ULL}}')
        return (''.join(declarations) +
                f'inline constexpr std::array<vclp::runtime::ParameterValue,{len(entries)}> {name}{{{{' +
                ','.join(entries) + '}};\n')

    aux_artifacts, aux_definitions, aux_specs, aux_compiles = [], [], [], []
    for index, (app, aux) in enumerate(zip(applications, auxiliaries), 1):
        tag = index + 1
        params = all_params[index - 1]
        outputs = [aux, *(item['token'] for item in app.get('outputs', []))]
        objects = [item['object_id'] for _, item, _ in params]
        definition = json.loads(compile_task_bindings(
            catalog, 1, tag, f'App{index}', inputs=[ids[key] for key in app['inputs']], outputs=[ids[key] for key in outputs if key not in moved],
            parameters=objects, structured={key: layouts[key] for key in objects if key in layouts}))
        aux_artifacts.append(app | {'bindings': definition})
        include = directory / f'app{index}'
        include.mkdir()
        (include / 'project_tokens.h').write_text(header +
            f'#define PROJECT_TASK_ID {9 + index}u\n' +
            ''.join(f'#define PROJECT_{key} {(tag << 16) | catalog.handle(ids[key]).index}u\n'
                    for key in [*app['inputs'], *outputs]) +
            ''.join(f'#define PROJECT_{token} {(tag << 16) | catalog.handle(item["object_id"]).index}u\n'
                    for token, item, _ in params))
        symbol = f'project_application_{index}'
        aux_definitions.append(f'extern "C" const vclp_app_desc_v1_t* {symbol}(void);\n' +
                               cpp_bindings(f'project_app_{index}_bindings', definition) +
                               cpp_parameters(f'project_app_{index}_parameters', definition))
        aux_specs.append(f'{{{symbol},project_app_{index}_bindings,project_app_{index}_parameters,{tag},'
                         f'{9 + index},{app["core"]},{app["period_ns"]}ULL}}')
        app_source = application_sources[index - 1]
        compiler, standard = ('cc', '-std=c11') if app_source.suffix == '.c' else ('c++', '-std=c++20')
        obj = f'app{index}.o'
        aux_compiles.append([compiler, standard, '-I', str(include), '-I', str(directory), '-I', str(ROOT), '-I', str(ROOT / 'contracts/abi'),
                             f'-Dvclp_get_app_v1={symbol}', '-c', str(app_source), '-o', obj])

    task_definitions = []
    task_specs = []
    for task in tasks:
        name = f'project_task_{task["id"]}'
        task_definitions.extend((cpp_bindings(name, task['bindings']), cpp_parameters(name + '_parameters', task['bindings'])))
        task_specs.append(f'{{{name},{name}_parameters,{task["application"]},{task["id"]},{task["period_ns"]}ULL}}')

    descriptor = {
        'schema': 1, 'can_tx': bool(tx_routes), 'rx_profile': profile, 'independent_rx': True,
        'parameter_bank': True, 'deferred_start': True,
        'log_channel_limit': log_limits['channel_limit'], 'log_rate_limit': log_limits['rate_limit'],
        'operation': operation, 'active_cell': active_cell, 'outputs': primary_outputs,
        'primary_core': spec['core'], 'streaming': streaming, 'applications': aux_artifacts,
        'rx_route': routes[0], 'extra_rx': routes[1:], 'bindings': json.loads(bindings),
    }
    if tx_routes:
        descriptor['tx_routes'] = tx_routes
    if tasks:
        descriptor.update(tasks=tasks, owner_tick_ns=tick)
    peer_imports = set()
    if placement_plan is not None:
        if plan_only:
            raise ValueError('Native placement requires a Host build')
        placement_plan = Path(placement_plan)
        exported = json.loads(placement_plan.read_bytes())
        graph = placement_plan.with_name('placement.json').read_bytes()
        source_hashes = {
            (f'app{index}/' if index else '') + f'source{app.suffix}': sha256(app.read_bytes()).hexdigest()
            for index, app in enumerate([source, *application_sources])
        }
        if (exported['project_id'] != str(namespace)
                or any(exported['sha256'].get(path) != digest for path, digest in source_hashes.items())
                or exported['sha256']['catalog.json'] != catalog.sha256
                or (tx_routes and exported['sha256'].get('project_tx.h') !=
                    sha256((directory / 'project_tx.h').read_bytes()).hexdigest())
                or exported['sha256']['placement.json'] != sha256(graph).hexdigest()
                or graph != canonical_bytes(portable_placement(descriptor))):
            raise ValueError('Placement export does not match the admitted project')
        placement = json.loads(graph)
        nodes = {item['task']: item['node'] for item in placement['participants']}
        if set(nodes.values()) != {1, 2}:
            raise ValueError('Distributed execution requires applications on both RT nodes')
        periods = {task: task_period for task, (_, task_period) in tx_tasks.items()}
        descriptor['peer_groups'] = peer_groups(placement, periods)
        for group in descriptor['peer_groups']:
            for identity, scalar in group['objects'].items():
                slot = catalog.handle(identity).index
                peer_imports.add((group['destination'], group['source'], group['stream'], slot, scalar))
        descriptor['placement'] = placement

    abi = {'major': 1, 'minor': 2 if layouts else 1}
    if plan_only:
        sources = []
        for index, app_source in enumerate([source, *application_sources]):
            include = directory / f'app{index}' if index else directory
            relative = (include / f'source{app_source.suffix}').relative_to(directory)
            (directory / relative).write_bytes(app_source.read_bytes())
            sources.append({'source': relative.as_posix(), 'tokens': (include / 'project_tokens.h').relative_to(directory).as_posix(),
                            'entry': f'project_application_{index}' if index else 'vclp_get_app_v1'})
        documents = {
            'catalog.json': catalog.export(), 'dataset.json': dataset.serialized,
            'logging.json': canonical_bytes(logging), 'resources.json': canonical_bytes(resources),
            'bindings.json': canonical_bytes({key: value for key, value in descriptor.items()
                                             if key not in {'independent_rx', 'deferred_start', 'parameter_bank'}}),
        }
        if distributed_plan:
            documents['placement.json'] = canonical_bytes(portable_placement(descriptor))
        for name, data in documents.items():
            (directory / name).write_bytes(data)
        files = {path.relative_to(directory).as_posix(): sha256(path.read_bytes()).hexdigest()
                 for path in sorted(directory.rglob('*')) if path.is_file()}
        plan = directory / 'project-plan.json'
        plan.write_bytes(canonical_bytes({'schema': 1, 'project_id': str(namespace), 'abi': abi,
                                          'applications': sources, 'sha256': files}))
        return {'plan': str(plan)}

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
        f'inline constexpr uint64_t project_tick_ns = {tick}ULL;\n' +
        f'inline constexpr bool project_distributed = {str(placement_plan is not None).lower()};\n' +
        f'inline constexpr std::array<ProjectPeerSpec,{len(peer_imports)}> project_peer_imports{{{{' +
        ','.join('{' + ','.join(map(str, item)) + '}' for item in sorted(peer_imports)) + '}};\n' +
        f'inline constexpr unsigned project_tx_depth = {TX_NATIVE_DEPTH};\n' +
        f'inline constexpr std::array<ProjectTxSpec,{len(tx_routes)}> project_tx_routes{{{{' +
        ','.join(f'{{{item["task"]},{{{item["identifier"]},{item["bus"]},{item["flags"]}}}}}'
                 for item in tx_routes) + '}};\n' +
        f'inline constexpr unsigned project_trace_records = {4 if active_cell else 0};\n' +
        'using vclp::runtime::Binding;\n' + cpp_bindings('project_bindings', json.loads(bindings)) +
        cpp_parameters('project_parameters', json.loads(bindings)) +
        ''.join(task_definitions) +
        f'inline constexpr std::array<ProjectTaskSpec,{len(task_specs)}> project_tasks{{{{' +
        ','.join(task_specs) + '}};\n' +
        ''.join(aux_definitions) + f'inline constexpr std::array<ProjectAppSpec,{len(aux_specs)}> project_aux_specs{{{{' +
        ','.join(aux_specs) + '}};\n' +
        'inline constexpr unsigned project_input_slots[]{' +
        ','.join(str(tokens[key] & 65535) for key in inputs) + '};\n' +
        f'inline constexpr unsigned project_store_slots={len(ids) + len(parameter_objects)};\n' +
        f'inline constexpr unsigned output_slot={tokens["OUTPUT"] & 65535},'
        f' project_core={spec["core"]};\n' +
        f'inline constexpr uint64_t project_period_ns={period}ULL;\n' +
        f'inline constexpr unsigned project_rx_id={routes[0]["identifier"]}, project_bus={routes[0]["bus"]};\n' +
        f'inline constexpr unsigned project_rx_flags={flags};\n' +
        f'inline constexpr uint64_t project_max_age_ns={profile["max_age_ns"]}ULL;\n' +
        f'inline constexpr bool project_invalidate_stale={str(profile["invalidate_stale"]).lower()};\n' +
        'inline constexpr struct ProjectRxWire { unsigned length; bool fd; } project_wires[]{' +
        ','.join(wire_code) + '};\n' +
        'inline void bind_project_routes(vclp::signal_store::Store& store, std::vector<vclp::can::RxRoute>& routes) {\n' +
        ''.join(route_code) + '}\n' +
        'inline constexpr vclp::runtime::ParameterRevision project_revision{' +
        ','.join(map(str, bytes.fromhex(dataset.identity))) + '};\n')
    build_commands = []
    for command in aux_compiles:
        effective = [*command[:2], *optimization_flags, *command[2:]]
        build_commands.append(effective)
        _run(effective, directory)
    aux_links = [command[-1] for command in aux_compiles]
    includes = ['-I', str(ROOT), '-I', str(ROOT / 'contracts/abi'), '-I', str(directory)]
    compiler, standard = ('cc', '-std=c11') if source.suffix == '.c' else ('c++', '-std=c++20')
    app_compile = [compiler, standard, *optimization_flags, *includes, '-c', str(source), '-o', 'app.o']
    host_link = ['c++', '-std=c++20', '-pthread', *optimization_flags, *includes,
                 str(ROOT / 'core/runtime/host.cpp'),
                 str(Path(__file__).with_name('project_runner.cpp')), 'app.o', *aux_links,
                 '-o', 'project-host']
    build_commands.extend((app_compile, host_link))
    _run(app_compile, directory)
    _run(host_link, directory)

    # Same digest-named layout as SysAdmin's bundle transfer. Artifact
    # integrity is checked here. Device-specific admission remains separate.
    def artifact(data):
        digest = sha256(data).hexdigest()
        (directory / digest).write_bytes(data)
        return 'sha256:' + digest

    firmware = artifact((directory / 'project-host').read_bytes())
    configuration = canonical_bytes(descriptor | {'firmware': firmware})
    (directory / 'project-config.json').write_bytes(configuration)
    component = {'firmware': firmware, 'apps': [artifact(configuration)]}
    targets = ('RT_A', 'RT_B') if placement_plan is not None else ('RT_A' if spec['core'] < 2 else 'RT_B',)
    definition = {'project_id': str(namespace), 'variant_id': str(uuid5(namespace, 'host-passive')),
                  'hardware_profile': 'SN01-HOST-LOCAL', 'abi': abi,
                  'catalog_hash': artifact(catalog.export()), 'dataset': artifact(dataset.serialized),
                  'logging': artifact(canonical_bytes(logging)), 'resources': artifact(canonical_bytes(resources)),
                  'components': dict.fromkeys(targets, component)}
    identity = sha256(canonical_bytes(definition)).hexdigest()
    raw = canonical_bytes(dict(definition, deployment_id='sha256:' + identity))
    manifest = DeploymentManifest.parse(raw)
    for digest in (*manifest.references(), manifest.catalog):
        if sha256((directory / digest).read_bytes()).hexdigest() != digest:
            raise ValueError('Generated bundle failed component verification')
    (directory / 'manifest.json').write_bytes(raw)
    compiler_names = sorted({command[0] for command in build_commands})
    compiler_identities = {name: _compiler_identity(name) for name in compiler_names}
    return {'manifest': str(directory / 'manifest.json'), 'executable': str(directory / 'project-host'),
            'identity': manifest.identity, 'activation': 'Local Host only. Device admission is unavailable.',
            'host_build': {'profile': build_profile, 'optimization_flags': optimization_flags,
                           'compiler_identities': compiler_identities,
                           'commands': build_commands,
                           'executable_sha256': firmware.removeprefix('sha256:')}}


def smoke(executable, value):
    path = Path(executable).resolve()
    return float(_run([str(path), str(value)], path.parent))
