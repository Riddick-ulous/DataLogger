"""Generate the admitted host reference package using the existing compilers."""
import json
from pathlib import Path
import sys
from uuid import UUID, uuid5

from core.admission.resources import RESOURCES, evaluate
from core.can.dbc_rx import compile_route
from core.can.dbc_tx import compile_tx
from core.catalog.catalog import Catalog, dbc_source_key
from core.config_compiler.runtime_bindings import compile_task_bindings
from core.datasets.revision import Dataset


ROOT = Path(__file__).parent
GENERATION = 1
NS = UUID('92e8b769-c80d-4782-be70-4249ec7cc772')
PEERS = {'Traction': 'Thermal', 'Energy': 'Dynamics'}


def compile_profile():
    design = json.loads((ROOT / 'interfaces.json').read_text())
    scalar = {'kind': 'f64', 'allow_nan': False, 'allow_inf': False}
    objects = [dict(object_id=s['object_id'], name=s['name'], owner=s['owner'], unit=s['unit'],
                    dimension=s['dimension'], type=scalar, kind='signal',
                    source_key=dbc_source_key(str(s['bus']), False, s['identifier'], s['message'], s['signal']),
                    capabilities=['measurable', 'loggable', 'override'] if s['owner'] == 'PlantCAN'
                    else ['measurable', 'loggable', 'telemetry']) for s in design['signals']]
    defaults = {}
    for app in design['apps']:
        name = app['owner']
        gain = str(uuid5(NS, f'Reference.{name}.Gain'))
        app['gain'] = gain
        defaults[gain] = 1.0
        objects.append(dict(object_id=gain, name=f'Reference.{name}.Gain', owner='Calibration',
                            unit='1', dimension='scalar', type=scalar, kind='parameter',
                            source_key=f'reference:{name}:gain', capabilities=['calibratable']))
    catalog = Catalog(objects, design['units'], GENERATION)
    dataset = Dataset.create(catalog, defaults)
    signals = {s['object_id']: s for s in design['signals']}
    outputs = {app['owner']: app['outputs'][0] for app in design['apps']}
    for index, app in enumerate(design['apps']):
        name, core = app['owner'], app['user_core']
        source, result = signals[app['inputs'][0]], signals[app['outputs'][0]]
        dbc = (ROOT / f'bus{core}.dbc').read_text()
        rx_id, mux, field = compile_route(dbc, source['message'], source['signal'])
        report = compile_tx(dbc, result['message'], fd=True, brs=True)
        tx_field, = report.fields
        if (core != index or core != source['bus'] or core != result['bus'] or rx_id != source['identifier']
                or report.identifier != result['identifier'] or report.length != 8 or mux is not None
                or tx_field.bits != tuple(range(32)) or not tx_field.signed
                or tx_field.offset or str(tx_field.factor) != '1/1000'):
            raise ValueError(f'{name}: declarations outside the statically admitted host profile')
        peer = outputs[PEERS[name]] if name in PEERS else None
        inputs = app['inputs'] + ([peer] if peer else [])
        artifact = json.loads(compile_task_bindings(catalog, GENERATION, index + 1, name,
                                                   inputs=inputs, outputs=app['outputs'], parameters=[app['gain']]))
        app.update(node=1 + core // 2, task=100 + index, rx_id=rx_id, tx_id=result['identifier'],
                   peer=peer, peer_core=next((x['user_core'] for x in design['apps'] if x['outputs'][0] == peer), None),
                   bindings=artifact['bindings'], input_slot=catalog.handle(source['object_id']).index,
                   output_slot=catalog.handle(result['object_id']).index,
                   gain_slot=catalog.handle(app['gain']).index,
                   peer_slot=catalog.handle(peer).index if peer else None,
                   rx_field=field.__dict__)
    return design, catalog, dataset


def resource_contract(design):
    apps = design['apps']
    demand = dict.fromkeys(RESOURCES, 0)
    capacity = dict.fromkeys(RESOURCES, 0)
    mandatory = dict.fromkeys(RESOURCES, 0)
    for name in ('state_bytes', 'stack_bytes', 'workspace_bytes'):
        demand[name] = sum(app[name] for app in apps)
    capacity.update(state_bytes=32_768, stack_bytes=131_072, workspace_bytes=131_072,
                    signal_store_bytes=4096, ipc_bytes=8192, can_bits_per_second=4_000_000,
                    ethernet_bits_per_second=100_000_000, capture_bytes_per_second=512_000,
                    recording_bytes_per_second=4_000_000, recording_queue_bytes=262144,
                    calibration_bank_bytes=4096, calibration_scratch_bytes=4096, journal_bytes=131072,
                    measurement_slots=64, telemetry_slots=16)
    # Native queues: four times four copied CAN requests, plus output and peer staging.
    rate = sum(10**9 // app['period_ns'] for app in apps)
    demand.update(signal_store_bytes=2*12*64, ipc_bytes=4096, can_bits_per_second=rate*320 + 4*100*160,
                  ethernet_bits_per_second=64_000, capture_bytes_per_second=rate*96 + 32_000,
                  recording_bytes_per_second=1_000_000, recording_queue_bytes=131072,
                  calibration_bank_bytes=1024, calibration_scratch_bytes=1024, journal_bytes=4096,
                  measurement_slots=8, telemetry_slots=4)
    # One quiescent Dynamics replacement can be prepared beside the running
    # context. It shares the existing Store slots and SPSC publication ring.
    # Charge its declared memory, an extra four-entry TX port and local state
    # and calibration staging. It cannot consume a second cyclic CPU budget.
    dynamics = apps[0]
    for name in ('state_bytes', 'stack_bytes', 'workspace_bytes'):
        demand[name] += dynamics[name]
    demand['ipc_bytes'] += 512
    demand['calibration_bank_bytes'] += 256
    demand['calibration_scratch_bytes'] += 256
    demand['journal_bytes'] += 4096
    mandatory.update(recording_bytes_per_second=500_000, recording_queue_bytes=32768, journal_bytes=32768)
    tasks = [dict(id=app['owner'], core=str(app['user_core']), period_ns=app['period_ns'],
                  execution_budget_ns=app['declared_execution_budget_ns']) for app in apps]
    return (dict(capacity=capacity, mandatory_system=mandatory,
                 core_budget_ppm={str(i): 500_000 for i in range(4)}),
            dict(resources=demand, tasks=tasks))


def admission(design):
    apps = design['apps']
    result = evaluate(*resource_contract(design))
    if (len(apps) != 4 or [app['user_core'] for app in apps] != list(range(4)) or
            not result['admitted'] or any(app['can_requests_per_release'] != 1
                                           or app['max_output_values_per_release'] != 1 for app in apps)):
        raise ValueError(f'Reference host profile rejected: {result["rejections"]}')
    return result


def generate(directory):
    design, catalog, dataset = compile_profile()
    report = admission(design)
    (directory / 'reference.catalog.json').write_bytes(catalog.export())
    (directory / 'reference.dataset.json').write_bytes(dataset.serialized)
    (directory / 'reference.profile.json').write_text(json.dumps(design | {'admission': report}, sort_keys=True))
    c = ['#pragma once']
    cpp = ['#pragma once', '#include "core/runtime/host.hpp"', '#include "core/can/acquisition.hpp"']
    cpp.append('inline constexpr vclp::runtime::ParameterRevision reference_revision{' +
               ','.join(map(str, bytes.fromhex(dataset.identity))) + '};')
    cpp.append(f'inline constexpr unsigned reference_slots = {len(json.loads(catalog.export())["objects"])};')
    for index, app in enumerate(design['apps']):
        tag = (index + 1) << 16
        entries = {'INPUT': tag | app['input_slot'], 'OUTPUT': tag | app['output_slot'],
                   'GAIN': tag | app['gain_slot'], 'PEER': (tag | app['peer_slot']) if app['peer'] else 0,
                   'BUS': index, 'TASK': app['task'], 'TX': app['tx_id'], 'PERIOD': app['period_ns']}
        c.extend(f'#define REF_{key}_{index} {value}u' for key, value in entries.items())
        slots = ['{}'] * len(json.loads(catalog.export())['objects'])
        for record in app['bindings']:
            slots[record['token'] & 0xffff] = '{' + ','.join(str(record[key]).lower() for key in
                ('token', 'type', 'readable', 'writable', 'allow_nan', 'allow_inf', 'parameter')) + '}'
        cpp.append(f'inline constexpr vclp::runtime::Binding ref_bindings_{index}[]{{' + ','.join(slots) + '};')
    cpp.append('inline constexpr std::span<const vclp::runtime::Binding> reference_bindings[]{' +
               ','.join(f'ref_bindings_{i}' for i in range(4)) + '};')
    cpp.append('struct ReferenceApp { unsigned node, core, task, input, output, gain, peer, rx, tx;'
               ' unsigned period, deadline; vclp::can::Field field; double factor, offset; };')
    cpp.append('inline constexpr ReferenceApp reference_apps[]{')
    for app in design['apps']:
        f = app['rx_field']
        fields = [app[key] for key in ('node', 'user_core', 'task', 'input_slot', 'output_slot', 'gain_slot')]
        fields += [app['peer_slot'] if app['peer'] else 65536, app['rx_id'], app['tx_id'], app['period_ns'], app['deadline_ns']]
        fields += ['{' + ','.join(str(f[k]).lower() for k in ('start', 'width', 'motorola', 'signed')) + '}',
                   f['factor'], f['offset']]
        cpp.append('    {' + ', '.join(map(str, fields)) + '},')
    cpp.append('};')
    (directory / 'reference_tokens.h').write_text('\n'.join(c) + '\n')
    (directory / 'reference_bindings.hpp').write_text('\n'.join(cpp) + '\n')


if __name__ == '__main__':
    generate(Path(sys.argv[1]))
