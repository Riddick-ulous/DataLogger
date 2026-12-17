"""Generate the minimal static 011D application profile with Central compilers."""
import argparse
import json
from pathlib import Path
import sys
from uuid import UUID

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
from core.catalog.catalog import Catalog
from core.config_compiler.runtime_bindings import compile_task_bindings
from core.can.dbc_rx import compile_route


def generate(out):
    out.mkdir(parents=True, exist_ok=True)
    identities = [str(UUID(int=i)) for i in (1, 2, 3)]
    objects = []
    for i, (name, kind, owner, caps) in enumerate((
            ('Signal.GainInput', 'signal', 'CanRx', ['measurable', 'loggable']),
            ('Signal.GainOutput', 'signal', 'Task9', ['measurable', 'loggable']),
            ('Parameter.Gain', 'parameter', 'Calibration', ['calibratable']))):
        objects.append({'object_id': identities[i], 'name': name, 'kind': kind,
                        'owner': owner, 'source_key': '011d:'+str(i), 'unit': '1',
                        'dimension': 'scalar', 'capabilities': caps,
                        'type': {'kind': 'f64', 'allow_nan': False, 'allow_inf': False}})
    generation, tag, task = 3, 3, 9
    catalog = Catalog(objects, {'1': 'scalar'}, generation)
    raw = compile_task_bindings(catalog, generation, tag, 'Task9', inputs=identities[:1],
                                outputs=identities[1:2], parameters=identities[2:])
    artifact = json.loads(raw)
    by_id = {row['object_id']: row for row in artifact['bindings']}
    tokens = [by_id[i]['token'] for i in identities]
    if len(set(tokens)) != 3 or any(t >> 16 != tag for t in tokens):
        raise ValueError('Unexpected binding allocation')
    out.joinpath('gain_tokens.h').write_text(
        '#pragma once\n' + ''.join(f'#define GAIN_{k} {v}u\n' for k,v in zip(
            ('INPUT','OUTPUT','PARAMETER','GENERATION','TAG','TASK'), (*tokens,generation,tag,task))),
        encoding='ascii')
    rows = []
    for entry in artifact['bindings']:
        while len(rows) < (entry['token'] & 0xffff):
            rows.append('    {},')
        fields = [str(entry[k]).lower() for k in ('token','type','readable','writable',
                                                  'allow_nan','allow_inf','parameter')]
        rows.append('    {'+', '.join(fields)+'},')
    identifier, mux, field = compile_route(Path(__file__).with_name('gain.dbc').read_text(),
                                            'GainInput','Value')
    if mux is not None:
        raise ValueError('Unexpected multiplexer')
    out.joinpath('gain_profile.hpp').write_text(
        '#pragma once\n#include "gain_tokens.h"\n#include "core/runtime/host.hpp"\n'
        '#include "core/can/acquisition.hpp"\n'
        'inline constexpr vclp::runtime::Binding gain_bindings[]{\n'+'\n'.join(rows)+'\n};\n'
        f'inline constexpr unsigned gain_can_id = {identifier};\n'
        'inline constexpr vclp::can::Signal gain_signal{' + str(tokens[0] & 0xffff) + ', {'
        + ', '.join(str(x).lower() for x in (field.start,field.width,field.motorola,field.signed))
        + '}, '+repr(field.factor)+', '+repr(field.offset)+', {}};\n', encoding='ascii')
    out.joinpath('gain.catalog.json').write_bytes(catalog.export())
    out.joinpath('gain.bindings.json').write_bytes(raw)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('out', type=Path)
    generate(p.parse_args().out)
