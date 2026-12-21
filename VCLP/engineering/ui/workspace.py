"""Versioned UI-only profiles adapted from ClusterManager workspace_model.py.

Source revision f3cbf1a75549f68ec392381976df2f613d8dfae4. Qt owns dock geometry.
"""

from base64 import b64decode, b64encode
from dataclasses import asdict, dataclass
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID, uuid4


MAX_FILE = 1024 * 1024
MAX_DISPLAYS = 32
KINDS = ('Numeric', 'Graph', 'Gauge', 'Table', 'Status')


def name_value(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 80 or any(ord(char) < 32 for char in value):
        raise ValueError('Invalid workspace or display name')
    return value.strip()


def catalog_id(value):
    if not isinstance(value, str):
        raise ValueError('Expected a Catalog UUID')
    identity = UUID(value)
    if not identity.int or str(identity) != value:
        raise ValueError('Expected a canonical nonzero UUID')
    return value


@dataclass(frozen=True, slots=True)
class DisplayConfig:
    id: str
    kind: str
    title: str
    bindings: tuple[str, ...]
    interval_ms: int = 0
    gauge_min: int = 0
    gauge_max: int = 100

    @classmethod
    def create(cls, kind, title, bindings):
        return cls(str(uuid4()), kind, title, tuple(bindings))

    def __post_init__(self):
        catalog_id(self.id)
        name_value(self.title)
        if self.kind not in KINDS:
            raise ValueError('Unknown display type')
        limit = 8 if self.kind == 'Table' else 1
        if (not isinstance(self.bindings, tuple) or not 1 <= len(self.bindings) <= limit
                or len(set(map(catalog_id, self.bindings))) != len(self.bindings)):
            raise ValueError(f'{self.kind} accepts 1–{limit} distinct Catalog signals')
        if type(self.interval_ms) is not int or not 0 <= self.interval_ms <= 10_000:
            raise ValueError('Subscription delivery interval must be 0–10000 ms')
        if (type(self.gauge_min) is not int or type(self.gauge_max) is not int or
                not -(2 ** 63) <= self.gauge_min < self.gauge_max <= 2 ** 64 - 1):
            raise ValueError('Gauge bounds must be increasing integers')


@dataclass(frozen=True, slots=True)
class CalibrationView:
    catalog_sha256: str
    object_id: str | None
    search: str
    plane: str
    active_cell: bool

    def __post_init__(self):
        if (not isinstance(self.catalog_sha256, str) or re.fullmatch(r'[0-9a-f]{64}', self.catalog_sha256) is None
                or not isinstance(self.search, str) or len(self.search) > 160
                or self.plane not in ('', 'scalar', 'cell', 'x', 'y') or type(self.active_cell) is not bool):
            raise ValueError('Invalid Calibration workspace preferences')
        if self.object_id is not None:
            catalog_id(self.object_id)


@dataclass(frozen=True, slots=True)
class Workspace:
    name: str
    application: str
    geometry: bytes
    docks: bytes
    displays: tuple[DisplayConfig, ...] = ()
    calibration: CalibrationView | None = None

    def __post_init__(self):
        name_value(self.name)
        if self.application not in ('FindSys', 'SysAdmin', 'SysInspect'):
            raise ValueError('Unknown workspace application')
        if any(not isinstance(value, bytes) or len(value) > MAX_FILE // 4 for value in (self.geometry, self.docks)):
            raise ValueError('Invalid workspace layout payload')
        if len(self.displays) > MAX_DISPLAYS or len({display.id for display in self.displays}) != len(self.displays):
            raise ValueError('Invalid display count or duplicate display identity')
        if (self.displays or self.calibration is not None) and self.application != 'SysAdmin':
            raise ValueError('Only SysAdmin profiles support live displays or Calibration preferences')


def _decode_layout(value):
    if not isinstance(value, str):
        raise ValueError('Invalid workspace layout encoding')
    return b64decode(value, validate=True)


def load_workspace(path):
    with Path(path).open('rb') as stream:
        encoded = stream.read(MAX_FILE + 1)
    if len(encoded) > MAX_FILE:
        raise ValueError('Workspace file exceeds the size budget')
    data = json.loads(encoded)
    if not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] not in (1, 2):
        raise ValueError('Unsupported workspace version. Use an explicit migration.')
    fields = {'version', 'name', 'application', 'geometry', 'docks', 'displays'}
    if set(data) != (fields | {'calibration'} if data['version'] == 2 else fields):
        raise ValueError('Unexpected workspace fields')
    calibration = None
    if data['version'] == 2:
        raw = data['calibration']
        if not isinstance(raw, dict) or set(raw) != set(CalibrationView.__dataclass_fields__):
            raise ValueError('Unexpected Calibration workspace fields')
        calibration = CalibrationView(**raw)
    displays = data['displays']
    if not isinstance(displays, list) or len(displays) > MAX_DISPLAYS:
        raise ValueError('Invalid workspace display count')
    configs = []
    for raw in displays:
        if not isinstance(raw, dict) or set(raw) != set(DisplayConfig.__dataclass_fields__) or not isinstance(raw['bindings'], list):
            raise ValueError('Unexpected display configuration fields')
        configs.append(DisplayConfig(**(raw | {'bindings': tuple(raw['bindings'])})))
    return Workspace(data['name'], data['application'], _decode_layout(data['geometry']),
                     _decode_layout(data['docks']), tuple(configs), calibration)


def save_workspace(path, profile):
    path = Path(path)
    data = {'version': 1, 'name': profile.name, 'application': profile.application,
            'geometry': b64encode(profile.geometry).decode('ascii'),
            'docks': b64encode(profile.docks).decode('ascii'),
            'displays': [asdict(display) for display in profile.displays]}
    if profile.calibration is not None:
        data.update(version=2, calibration=asdict(profile.calibration))
    encoded = json.dumps(data, indent=2)
    with NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(encoded)
            stream.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
