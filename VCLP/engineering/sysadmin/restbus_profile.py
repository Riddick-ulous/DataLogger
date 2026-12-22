"""Compile explicit project-local restbus drafts for trusted Host SIL."""
from dataclasses import dataclass
from pathlib import Path
import re

from core.can.dbc_tx import compile_tx
from simulation.transports.restbus import MAX_ROUTES, MAX_TIME, Route


@dataclass(frozen=True)
class RestbusMessage:
    route: Route
    values: dict
    start_ns: int | None


def compile_profile(declarations, root):
    root = Path(root).resolve()
    keys = {'name', 'bus', 'dbc', 'message', 'fd', 'brs', 'values', 'start_ns',
            'deadline_ns', 'interval_ns', 'jitter_ns', 'min_event_ns'}
    if not isinstance(declarations, list) or not 1 <= len(declarations) <= MAX_ROUTES:
        raise ValueError('Restbus project requires a bounded nonempty route list')
    compiled, owners, bindings = [], set(), set()
    for entry in declarations:
        if not isinstance(entry, dict) or set(entry) != keys:
            raise ValueError('Incomplete project restbus declaration')
        name, dbc, message = entry['name'], entry['dbc'], entry['message']
        if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,23}', name)
                or name in owners or not isinstance(dbc, str) or not isinstance(message, str)
                or type(entry['fd']) is not bool or type(entry['brs']) is not bool):
            raise ValueError('Invalid restbus source identity or DBC metadata')
        source = (root / dbc).resolve()
        if not source.is_relative_to(root):
            raise ValueError('Choose a restbus DBC within the project directory')
        with source.open('rb') as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError('Restbus DBC exceeds the import budget')
        codec = compile_tx(raw.decode('utf-8-sig'), message, fd=entry['fd'], brs=entry['brs'])
        route = Route(entry['bus'], f'restbus:{name}', codec, entry['deadline_ns'],
                      entry['interval_ns'], entry['jitter_ns'], entry['min_event_ns'])
        start = entry['start_ns']
        if route.key in bindings or bool(route.interval_ns) != (start is not None) or (
                start is not None and (type(start) is not int or not 0 <= start < MAX_TIME)):
            raise ValueError('Restbus route ownership or release phase conflicts')
        codec.encode(entry['values'])
        bindings.add(route.key)
        owners.add(name)
        compiled.append(RestbusMessage(route, dict(entry['values']), start))
    return tuple(compiled)
