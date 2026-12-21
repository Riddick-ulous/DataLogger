"""Bounded authored Host TX admission and C encoder generation from ICD-05 DBC fields."""
from fractions import Fraction
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
import re

from core.can.dbc_tx import compile_tx
from core.can.frame import DLC_LENGTHS

MAX_TX_ROUTES = 16
TX_NATIVE_DEPTH = 4
TX_BUS_BUDGET = 500_000


def compile_route(path, bus, message, *, fd=False, brs=False):
    if type(bus) is not int or not 0 <= bus < 4:
        raise ValueError('Select CAN bus 0–3')
    if type(fd) is not bool or type(brs) is not bool:
        raise ValueError('CAN FD and BRS require Boolean declarations')
    with Path(path).open('rb') as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError('DBC exceeds the import budget')
    frame = compile_tx(raw.decode('utf-8-sig'), message, fd=fd, brs=brs)
    if frame.mux or any(field.selector is not None for field in frame.fields):
        raise ValueError('Authored native TX currently requires a non-multiplexed DBC message')
    fields = []
    for field in frame.fields:
        limit = 1 << (len(field.bits) - int(field.signed))
        boundary = sorted((value - field.offset) / field.factor for value in (field.minimum, field.maximum))
        minimum = max(-limit if field.signed else 0, ceil(boundary[0]))
        maximum = min(limit - 1, floor(boundary[1]))
        if minimum > maximum:
            raise ValueError('DBC TX has no representable value in the admitted range')
        fields.append({'name': field.name, 'bits': list(field.bits), 'signed': field.signed,
                       'minimum': minimum, 'maximum': maximum, 'factor': str(field.factor), 'offset': str(field.offset)})
    return {'bus': bus, 'message': message, 'identifier': frame.identifier,
            'flags': int(frame.extended) | (2 if frame.fd else 0) | (4 if frame.brs else 0),
            'dlc': DLC_LENGTHS.index(frame.length), 'length': frame.length,
            'source_sha256': sha256(raw).hexdigest(), 'fields': fields}


def compile_routes(declarations, root, tasks):
    if not isinstance(declarations, list) or len(declarations) > MAX_TX_ROUTES:
        raise ValueError('Authored CAN TX route count outside admission')
    result = []
    for entry in declarations:
        if (not isinstance(entry, dict)
                or set(entry) != {'name', 'task', 'bus', 'dbc', 'message', 'fd', 'brs'}):
            raise ValueError('Invalid authored CAN TX declaration')
        path = (root / entry['dbc']).resolve()
        if not path.is_relative_to(root):
            raise ValueError('Choose a TX DBC within the project directory')
        result.append({'name': entry['name'], 'task': entry['task'],
                       **compile_route(path, entry['bus'], entry['message'], fd=entry['fd'], brs=entry['brs'])})
    admit_routes(result, tasks)
    return result


def admit_routes(routes, tasks):
    if not isinstance(routes, list) or len(routes) > MAX_TX_ROUTES:
        raise ValueError('Authored CAN TX route count outside admission')
    names, keys, rates = set(), set(), [0] * 4
    for route in routes:
        if not isinstance(route, dict) or set(route) != {
                'name','task','bus','message','identifier','flags','dlc','length','source_sha256','fields'}:
            raise ValueError('Invalid authored CAN TX metadata')
        name, task, bus = (route[key] for key in ('name', 'task', 'bus'))
        if (not isinstance(name, str) or not re.fullmatch(r'[A-Z][A-Z_0-9]{0,23}', name)
                or name in names or type(task) is not int or task not in tasks or type(bus) is not int
                or bus not in range(4) or bus // 2 != tasks[task][0] // 2):
            raise ValueError('Authored TX route requires a unique name and a task local to its bus')
        flags, identifier, dlc, length = (route[key] for key in ('flags', 'identifier', 'dlc', 'length'))
        if (any(type(value) is not int for value in (flags, identifier, dlc, length))
                or flags not in (0, 1, 2, 3, 6, 7) or not 0 <= identifier <= (0x1fffffff if flags & 1 else 0x7ff)
                or not 0 <= dlc <= (15 if flags & 2 else 8) or length != DLC_LENGTHS[dlc]):
            raise ValueError('Invalid authored TX frame format')
        key = bus, identifier, flags & 1
        if key in keys:
            raise ValueError('Conflicting CAN TX owners for bus, identifier and IDE')
        names.add(name)
        keys.add(key)
        bits = set()
        if (not isinstance(route['source_sha256'], str) or not re.fullmatch(r'[a-f0-9]{64}', route['source_sha256'])
                or not isinstance(route['message'], str) or not route['message']
                or not isinstance(route['fields'], list) or not route['fields']):
            raise ValueError('Invalid authored TX source metadata')
        for field in route['fields']:
            if not isinstance(field, dict) or set(field) != {'name','bits','signed','minimum','maximum','factor','offset'}:
                raise ValueError('Invalid authored TX field')
            positions = field['bits']
            if (not isinstance(positions, list) or not 1 <= len(positions) <= 64
                    or any(type(bit) is not int or not 0 <= bit < 8 * length for bit in positions)
                    or len(set(positions)) != len(positions) or not bits.isdisjoint(positions)
                    or not isinstance(field['name'], str) or type(field['signed']) is not bool
                    or any(type(field[key]) is not int for key in ('minimum', 'maximum'))):
                raise ValueError('Invalid authored TX field bounds')
            limit = 1 << (len(positions) - int(field['signed']))
            if not (-limit if field['signed'] else 0) <= field['minimum'] <= field['maximum'] < limit:
                raise ValueError('Invalid authored TX field bounds')
            for key in ('factor', 'offset'):
                value = field[key]
                if not isinstance(value, str) or len(value) > 1024 or not re.fullmatch(r'-?[0-9]+(?:/[1-9][0-9]*)?', value):
                    raise ValueError('Invalid authored TX field scale')
                if key == 'factor' and not Fraction(value):
                    raise ValueError('Invalid authored TX field scale')
            bits.update(positions)
        # Conservative logical Host allowance, independent of BRS.
        period = tasks[task][1]
        rates[bus] += ceil((2 * (80 + 8 * length)) * 1_000_000_000 / Fraction(period))
        if rates[bus] > TX_BUS_BUDGET:
            raise ValueError('Authored CAN TX demand exceeds the logical bus budget')
    return sum(rates)


def encoder_header(routes):
    lines = ['#pragma once', '#include "vclp_abi.h"', '#include "sdk/include/vclp_can.h"']
    for route in routes:
        fields = route['fields']
        args = [f'{"int64_t" if field["signed"] else "uint64_t"} raw_{i}' for i, field in enumerate(fields)]
        lines.append(f'static inline vclp_status_t project_send_{route["name"]}('
                     'vclp_ctx_t* ctx, uint64_t earliest, uint64_t deadline, uint32_t request_id, '
                     f'uint8_t priority, {", ".join(args)}) {{')
        for i, field in enumerate(fields):
            low, high = field['minimum'], field['maximum']
            signed = field['signed']
            width = 63 if signed else 64
            lower = -(1 << 63) if signed else 0
            bounds = []
            if low > lower:
                bounds.append(f'raw_{i} < {low}{"LL" if signed else "ULL"}')
            if high < (1 << width) - 1:
                bounds.append(f'raw_{i} > {high}{"LL" if signed else "ULL"}')
            if bounds:
                lines.append(f'    if ({" || ".join(bounds)}) return VCLP_INVALID;')
        lines.extend(('    uint8_t bytes[VCLP_CAN_TX_BYTES];',
                      '    vclp_can_tx_header(bytes, earliest, deadline, request_id, ' +
                      ', '.join(str(route[key]) for key in ('identifier','bus','dlc','flags','length')) + ', priority);'))
        for i, field in enumerate(fields):
            for index, bit in enumerate(field['bits']):
                lines.append(f'    bytes[{32 + bit // 8}] |= (((uint64_t)raw_{i} >> {index}) & 1u) << {bit % 8};')
        lines.extend(('    const vclp_api_v1_t* api = vclp_get_api_v1(ctx);',
                      '    return api ? api->can_send(ctx, bytes, sizeof(bytes)) : VCLP_INVALID;', '}'))
    return '\n'.join(lines) + '\n'
