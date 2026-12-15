"""Deterministic UI-only fixtures using the existing workspace schema."""
from uuid import UUID
from core.catalog.catalog import Catalog
from engineering.ui.workspace import DisplayConfig, Workspace


def identity(number):
    return str(UUID(int=number))


def catalog():
    def descriptor(number, kind, capabilities):
        return dict(object_id=identity(number), name=f'Signal.{number}', source_key=f'fixture:{number}',
                    owner='fixture', kind='signal', capabilities=capabilities, unit='1',
                    dimension='dimensionless', type=kind)
    return Catalog([descriptor(1, {'kind': 'u64'}, ['measurable']),
                    descriptor(2, {'kind': 'bool'}, ['measurable']),
                    descriptor(3, {'kind': 'bytes', 'max_length': 4}, ['measurable']),
                    descriptor(4, {'kind': 'u64'}, [])], {'1': 'dimensionless'}, 1)


def workspace():
    return Workspace('Support fixture', 'SysAdmin', b'', b'', (
        DisplayConfig(identity(101), 'Numeric', 'Value', (identity(1),)),
        DisplayConfig(identity(102), 'Graph', 'Trend', (identity(1),), 100),
        DisplayConfig(identity(103), 'Gauge', 'Gauge', (identity(1),), 50, 0, 1000),
        DisplayConfig(identity(104), 'Table', 'Table', (identity(1), identity(2))),
        DisplayConfig(identity(105), 'Status', 'Status', (identity(2),)),
    ))


def binding_cases():
    # These are schema-valid candidates for later actual widget admission tests.
    return {name: DisplayConfig(identity(200 + i), 'Numeric', name, (identity(number),))
            for i, (name, number) in enumerate((('unavailable', 99), ('bytes', 3), ('not_measurable', 4)))}
