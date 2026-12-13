"""Bounded local Engineering edit adapter over immutable CAL datasets."""
import json
from math import isfinite

from core.datasets.revision import Dataset


MAX_EDITS = 128


def materialize(catalog, base, edits, authorize):
    if not isinstance(edits, list) or not 1 <= len(edits) <= MAX_EDITS:
        raise ValueError(f'Expected 1–{MAX_EDITS} calibration edits')
    parameters = json.loads(base.serialized)['parameters']
    seen = set()
    for edit in edits:
        if not isinstance(edit, dict) or set(edit) != {'object', 'plane', 'coordinates', 'operation', 'value'}:
            raise ValueError('Invalid calibration edit')
        identity, plane, indices, operation, value = (edit[key] for key in
            ('object', 'plane', 'coordinates', 'operation', 'value'))
        if not isinstance(identity, str) or identity not in parameters or not authorize(identity):
            raise PermissionError('Calibration edit object is unavailable or denied')
        descriptor = catalog.resolve(catalog.handle(identity))
        kind = descriptor['kind']
        lengths = {'parameter': {'scalar': 0}, 'curve': {'cell': 1, 'x': 1},
                   'map': {'cell': 2, 'x': 1, 'y': 1}}[kind]
        if (not isinstance(plane, str) or plane not in lengths or not isinstance(indices, list)
                or len(indices) != lengths[plane] or any(type(i) is not int or not 0 <= i < 2**32 for i in indices)):
            raise ValueError('Invalid calibration coordinates')
        if (operation not in ('set', 'add') or plane != 'cell' and operation != 'set'
                or (type(value) not in (int, float) and not (plane == 'scalar' and type(value) is bool))
                or type(value) is float and not isfinite(value)
                or type(value) is int and value.bit_length() > 1024):
            raise ValueError('Invalid calibration operand')
        location = (identity, plane, tuple(indices))
        if location in seen:
            raise ValueError('Overlapping calibration edits')
        seen.add(location)
        if plane == 'scalar':
            parameters[identity] = value
        else:
            target = parameters[identity]['values' if plane == 'cell' else plane]
            try:
                for index in indices[:-1]:
                    target = target[index]
                index = indices[-1]
                target[index] = value if operation == 'set' else target[index] + value
            except IndexError as error:
                raise ValueError('Calibration coordinate is out of bounds') from error
    return Dataset.create(catalog, parameters)


def revision_sets(catalog, dataset, objects):
    """Hash the writes and Catalog-derived dependency closure in the given revision."""
    from hashlib import sha256
    from core.catalog.catalog import canonical_bytes

    values = json.loads(dataset.serialized)['parameters']
    writes = set(objects)
    if not writes or not writes <= values.keys():
        raise ValueError('Patch writes must identify admitted objects')
    graph = {identity: set() for identity in values}
    for identity in graph:
        declared = catalog.resolve(catalog.handle(identity)).get('dependencies', [])
        if (not isinstance(declared, list) or any(not isinstance(item, str) or item not in graph for item in declared)
                or len(set(declared)) != len(declared)):
            raise ValueError('Catalog dependency is not admitted in the local calibration group')
        for other in declared:
            graph[identity].add(other)
            graph[other].add(identity)
    closure, pending = set(writes), list(writes)
    while pending:
        for dep in graph[pending.pop()] - closure:
            closure.add(dep)
            pending.append(dep)

    def revisions(keys):
        return {key: sha256(canonical_bytes(values[key])).hexdigest() for key in sorted(keys)}

    return revisions(writes), revisions(closure - writes)
