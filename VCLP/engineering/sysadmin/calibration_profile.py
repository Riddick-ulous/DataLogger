"""Small fixed-shape authored calibration profile over canonical Dataset images."""
import re
from struct import iter_unpack, pack
from uuid import uuid5

from core.datasets.native_image import encode_native_image

MAX_PARAMETERS = 16
MAX_AXIS = 8
BANK_BYTES = MAX_PARAMETERS * (32 + 8 * (2 * MAX_AXIS + MAX_AXIS**2))
SCALAR = {'kind': 'f64', 'allow_nan': False, 'allow_inf': False}


def authored_parameters(namespace, declarations, owner="App"):
    """Return generated token, Catalog object and initial value for each declaration."""
    if not isinstance(declarations, list) or len(declarations) >= MAX_PARAMETERS:
        raise ValueError('Authored parameter count exceeds the profile')
    result = []
    for item in declarations:
        if not isinstance(item, dict) or set(item) != {'token', 'kind', 'initial'}:
            raise ValueError('A parameter requires token, kind and initial value')
        token, kind, value = (item[key] for key in ('token', 'kind', 'initial'))
        if not isinstance(token, str) or not re.fullmatch(r'[A-Z][A-Z_0-9]{0,23}', token):
            raise ValueError('Invalid authored parameter token')
        schema = SCALAR
        if kind in ('curve', 'map'):
            axes = ('x', 'y') if kind == 'map' else ('x',)
            if not isinstance(value, dict) or set(value) != {*axes, 'values'} or any(
                    not isinstance(value[axis], list) or not 1 <= len(value[axis]) <= MAX_AXIS for axis in axes):
                raise ValueError('Invalid authored parameter axes')
            shape = [len(value[axis]) for axis in axes]
            fields = [
                {'name': axis, 'unit': '1', 'type': {'kind': 'array', 'dimensions': [size], 'element': SCALAR}}
                for axis, size in zip(axes, shape)
            ]
            fields.append({'name': 'values', 'type': {'kind': 'array', 'dimensions': shape, 'element': SCALAR}})
            schema = {'kind': 'struct', 'revision': 1, 'fields': fields}
        elif kind != 'parameter':
            raise ValueError('Authored parameter kind must be parameter, curve or map')
        identity = str(uuid5(namespace, f'{owner}:parameter:{token}'))
        result.append((token, {
            'object_id': identity, 'name': f'{owner}.{token}', 'owner': owner,
            'type': schema, 'kind': kind, 'capabilities': ['calibratable'],
            'unit': '1', 'dimension': 'scalar', 'source_key': f'{namespace}:{owner}:parameter:{token}',
        }, value))
    return result


def structured_layouts(descriptors):
    layouts = {}
    for item in descriptors:
        if item['kind'] not in ('curve', 'map'):
            continue
        shape = next(field['type']['dimensions'] for field in item['type']['fields'] if field['name'] == 'values')
        size = 2 if item['kind'] == 'map' else 1
        if len(shape) != size or any(not 1 <= dimension <= MAX_AXIS for dimension in shape):
            raise ValueError('Structured parameter shape exceeds authored admission')
        layouts[item['object_id']] = {
            'max_x': shape[0], 'max_y': shape[1] if size == 2 else 0,
            'fixed': True, 'full_copy': True,
        }
    return layouts


def parameter_words(catalog, dataset, binding):
    identity = binding['object_id']
    if layout := binding.get('structured'):
        image = encode_native_image(catalog, dataset, identity,
                                    max_x=layout['max_x'], max_y=layout['max_y'], fixed=layout['fixed'])
        return [word for word, in iter_unpack('<Q', image)]
    return [int.from_bytes(pack('<d', dataset.read(identity)), 'little')]
