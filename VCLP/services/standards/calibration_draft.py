"""Approval-independent XCP draft translation. There is no network registration."""
from struct import calcsize, unpack

from contracts.catalog.model import validate_value
from services.calibration.patch import MAX_EDITS


FORMATS = dict(zip(
    ('u8', 'i8', 'u16', 'i16', 'u32', 'i32', 'u64', 'i64', 'f32', 'f64', 'bool', 'enum32'),
    ('B', 'b', 'H', 'h', 'I', 'i', 'Q', 'q', 'f', 'd', 'B', 'i'), strict=True))


class CalibrationDraft:
    """One bounded draft on an authorized session and an exact runtime binding."""

    def __init__(self, session, mapping, generation, catalog_hash, base, *, expected, binding):
        session._check('stage', 'calibration')
        if type(expected) is not int or not 1 <= expected <= MAX_EDITS:
            raise ValueError('XCP draft size outside admission')
        self.session = session
        self.catalog = session.calibration.catalog
        if (generation != mapping.generation or self.catalog.sha256 != catalog_hash
                or mapping.catalog_hash != catalog_hash):
            raise ValueError('XCP draft Catalog identity is stale')
        if session.calibration.active.identity != base:
            raise ValueError('XCP draft Working Calibration is stale')
        self.mapping, self.generation, self.catalog_hash, self.base = mapping, generation, catalog_hash, base
        self.binding, self.incarnation, self.expected = binding, binding(), expected
        self.edits = {}
        self.closed = False

    def _active(self):
        self.session._check('stage', 'calibration')
        if self.closed or self.incarnation != self.binding():
            raise ValueError('XCP draft binding expired or closed')
        if self.session.calibration.active.identity != self.base or self.session.calibration.fault:
            raise ValueError('XCP draft Working Calibration is stale or uncertain')

    def write(self, address, plane, coordinates, payload):
        self._active()
        obj = self.mapping.resolve(address, self.generation, self.catalog_hash, write=True)
        self.session._check('CELL', obj.object_id)
        descriptor = self.catalog.resolve(self.catalog.handle(obj.object_id))
        kind = descriptor['kind']
        schema = descriptor['type']
        dimensions = {'parameter': {'scalar': 0}, 'curve': {'cell': 1, 'x': 1},
                      'map': {'cell': 2, 'x': 1, 'y': 1}}.get(kind, {})
        if (not isinstance(plane, str) or plane not in dimensions
                or not isinstance(coordinates, (tuple, list)) or len(coordinates) != dimensions[plane]
                or any(type(index) is not int or not 0 <= index < 2**32 for index in coordinates)):
            raise ValueError('Invalid XCP parameter plane or coordinates')
        if plane != 'scalar':
            field = 'values' if plane == 'cell' else plane
            array = next(entry['type'] for entry in schema['fields'] if entry['name'] == field)
            if any(index >= length for index, length in zip(coordinates, array['dimensions'], strict=True)):
                raise ValueError('XCP parameter coordinate outside the declared shape')
            schema = array['element']
        fmt = FORMATS.get(schema['kind'])
        if fmt is None or not isinstance(payload, bytes) or len(payload) != calcsize('<' + fmt):
            raise ValueError('XCP transfer requires a complete typed scalar')
        value, = unpack('<' + fmt, payload)
        if schema['kind'] == 'bool':
            if value not in (0, 1):
                raise ValueError('Invalid XCP Boolean representation')
            value = bool(value)
        validate_value(schema, value)
        key = obj.object_id, plane, tuple(coordinates)
        if key in self.edits or len(self.edits) == self.expected:
            raise ValueError('Duplicated or excess XCP draft cell')
        self.edits[key] = {'object': obj.object_id, 'plane': plane, 'coordinates': list(coordinates),
                           'operation': 'set', 'value': value}

    def stage(self, identity, now_ns):
        self._active()
        if len(self.edits) != self.expected:
            raise ValueError('Incomplete XCP draft transfer')
        result = self.session.stage_patch(identity, self.base, list(self.edits.values()), now_ns)
        self.discard()
        return result

    def discard(self):
        """Close a local draft without touching Working Calibration."""
        self.edits.clear()
        self.closed = True
