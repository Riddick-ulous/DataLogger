"""WP3.03 host-side compilation of versioned storage sampling selections."""
from dataclasses import dataclass
from math import isfinite

from contracts.catalog.model import INTEGER_TYPES

from core.diagnostics.profiles import logging_plan


SECOND_NS = 10**9
MAX_USER_CHANNELS = 32_768
MAX_USER_RATE = 2_048_000


@dataclass(frozen=True)
class Sampling:
    object_id: str
    mode: str
    interval_ns: int
    delta: int | float = 0
    hysteresis: int | float = 0
    condition: str | None = None

    @property
    def reserved_rate(self):
        return (SECOND_NS + self.interval_ns - 1) // self.interval_ns

    def due(self, next_ns, now_ns):
        """Return the most recent periodic slot, missed slots and the next deadline."""
        if self.mode != 'periodic':
            raise ValueError('Only periodic selections have scheduled slots')
        if now_ns < next_ns:
            return None, 0, next_ns
        skipped = (now_ns - next_ns) // self.interval_ns
        scheduled = next_ns + skipped * self.interval_ns
        return scheduled, skipped, scheduled + self.interval_ns


@dataclass(frozen=True)
class LoggingTable:
    generation: int
    selections: tuple
    mandatory_ids: tuple
    reserved_user_rate: int

    @classmethod
    def compile(cls, declaration, catalog, *, channel_limit=MAX_USER_CHANNELS, rate_limit=MAX_USER_RATE):
        if (not isinstance(declaration, dict) or set(declaration) != {'schema', 'generation', 'selections'}
                or type(declaration['schema']) is not int or declaration['schema'] != 1
                or type(declaration['generation']) is not int or not 1 <= declaration['generation'] < 2**32):
            raise ValueError('Invalid Logging Table version or generation')
        rows = declaration['selections']
        if not isinstance(rows, list) or len(rows) > channel_limit:
            raise ValueError('Logging Table exceeds channel admission')
        core = logging_plan(())['system_core']
        mandatory = tuple(row['uuid'] for row in core['periodic'])
        seen, selections = set(), []
        for row in rows:
            if (not isinstance(row, dict) or not {'object_id', 'mode', 'interval_ns'} <= row.keys()
                    or row.keys() - {'object_id', 'mode', 'interval_ns', 'delta', 'hysteresis', 'condition'}):
                raise ValueError('Invalid Logging Table selection')
            identity, mode, interval = row['object_id'], row['mode'], row['interval_ns']
            if (not isinstance(identity, str) or identity in seen or identity in mandatory
                    or mode not in ('periodic', 'source_event', 'change', 'delta')
                    or type(interval) is not int or not 1 <= interval < 2**64):
                raise ValueError('Invalid, duplicate or mandatory Logging Table selection')
            try:
                obj = catalog.resolve(catalog.handle(identity))
            except KeyError as error:
                raise ValueError('Unknown Logging Table object') from error
            if obj['object_id'] != identity:
                raise ValueError('Logging Table requires a canonical Catalog UUID')
            if obj['kind'] != 'signal' or 'loggable' not in obj['capabilities']:
                raise ValueError('Catalog object is not recordable')
            kind = obj['type']['kind']
            if kind not in INTEGER_TYPES and kind not in ('bool', 'f32', 'f64'):
                raise ValueError('Logging Table requires scalar values')
            delta, hysteresis = row.get('delta', 0), row.get('hysteresis', 0)
            if mode == 'delta':
                allowed = (int, float) if kind in ('f32', 'f64') else (int,)
                if (kind in ('bool', 'enum32')
                        or any(type(n) not in allowed or (type(n) is float and not isfinite(n))
                               or (type(n) is int and n.bit_length() > 64) for n in (delta, hysteresis))
                        or not 0 <= hysteresis < delta):
                    raise ValueError('Invalid typed delta or hysteresis')
            elif 'delta' in row or 'hysteresis' in row:
                raise ValueError('Delta options require delta sampling')
            condition = row.get('condition')
            if condition is not None:
                if not isinstance(condition, str):
                    raise ValueError('Invalid logging condition')
                try:
                    gate = catalog.resolve(catalog.handle(condition))
                except KeyError as error:
                    raise ValueError('Unknown logging condition') from error
                if gate['object_id'] != condition or gate['kind'] != 'signal' or gate['type']['kind'] != 'bool':
                    raise ValueError('Recording condition must name a Boolean Catalog signal')
            seen.add(identity)
            selections.append(Sampling(identity, mode, interval, delta, hysteresis, condition))
        reserved = sum(item.reserved_rate for item in selections)
        if reserved > rate_limit:
            raise ValueError('Logging Table exceeds storage rate admission')
        return cls(declaration['generation'], tuple(selections), mandatory, reserved)
