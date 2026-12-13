"""Owner-thread sampling of native committed observations for the Python sink."""
from dataclasses import dataclass, replace
from math import isnan
from struct import unpack


_SCALARS = {1: 'B', 2: 'b', 3: 'H', 4: 'h', 5: 'I', 6: 'i', 7: 'Q', 8: 'q',
            9: 'f', 10: 'd', 11: 'B', 12: 'i'}


def scalar(row):
    fmt = _SCALARS[row.type]
    width = {'B': 1, 'b': 1, 'H': 2, 'h': 2, 'I': 4, 'i': 4, 'f': 4, 'Q': 8, 'q': 8, 'd': 8}[fmt]
    return unpack('<' + fmt, (row.bits & ((1 << (width * 8)) - 1)).to_bytes(width, 'little'))[0]


@dataclass
class Source:
    selection: object
    deadline: int
    current: object = None
    emitted: object = None
    last_ns: int | None = None
    delta_latched: bool = False
    missed: int = 0
    unavailable: int = 0
    limited: int = 0

    def wants_event(self, row):
        previous = self.emitted
        if self.selection.mode == 'source_event' or previous is None or row.quality != previous.quality:
            return True
        if not row.quality & 1:
            return False
        value, base = scalar(row), scalar(previous)
        if type(value) is float and (isnan(value) or isnan(base)):
            return isnan(value) != isnan(base)
        if self.selection.mode == 'change':
            return value != base
        distance = abs(value - base) if value != base else 0
        high = self.selection.delta
        if distance >= high:
            self.delta_latched = True
        elif distance <= high - self.selection.hysteresis:
            self.delta_latched = False
        return self.delta_latched


class LoggingCapture:
    def __init__(self, table, outputs, started_ns):
        self.table = table
        self.sources = {outputs[item.object_id]: Source(item, started_ns)
                        for item in table.selections}
        self.conditions = {outputs[item.condition]: None for item in table.selections if item.condition}
        self.output_slots = frozenset(self.sources.keys() | self.conditions.keys())
        self.catalog_slots = outputs

    def _enabled(self, source):
        condition = source.selection.condition
        if condition is None:
            return True
        sample = self.conditions[self.catalog_slots[condition]]
        return sample is not None and sample.quality & 1 and sample.bits == 1

    def _accept(self, source, row, scheduled_ns, now_ns):
        captured = replace(row, capture_ns=now_ns, scheduled_ns=scheduled_ns,
                           held=row.dispatch_ns < scheduled_ns or source.emitted == row)
        source.emitted, source.last_ns = row, now_ns
        source.delta_latched = False
        return captured

    def observe(self, rows, now_ns):
        # Resolve all Boolean conditions from this dispatch before evaluating user rows.
        for row in rows:
            if row.slot in self.conditions:
                self.conditions[row.slot] = row
        for row in rows:
            source = self.sources.get(row.slot)
            if source is None:
                continue
            if row.dropped_before and (source.current is None or row.commit != source.current.commit):
                source.unavailable += row.dropped_before
            source.current = row
            if source.selection.mode == 'periodic' or not self._enabled(source) or not source.wants_event(row):
                continue
            if source.last_ns is not None and now_ns - source.last_ns < source.selection.interval_ns:
                source.limited += 1
                continue
            yield self._accept(source, row, now_ns, now_ns)

    @property
    def deadline(self):
        return min((source.deadline for source in self.sources.values()
                    if source.selection.mode == 'periodic'), default=None)

    def advance(self, now_ns):
        for source in self.sources.values():
            if source.selection.mode != 'periodic':
                continue
            scheduled, missed, source.deadline = source.selection.due(source.deadline, now_ns)
            source.missed += missed
            if scheduled is None or not self._enabled(source):
                continue
            if source.current is None:
                source.unavailable += 1
            else:
                yield self._accept(source, source.current, scheduled, now_ns)

    def stats(self):
        return {source.selection.object_id: {'missed': source.missed, 'unavailable': source.unavailable,
                                             'rate_limited': source.limited}
                for source in self.sources.values()}
