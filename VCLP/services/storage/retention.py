"""One writer-owned retention policy over the authoritative session manifest."""
from dataclasses import dataclass
from shutil import disk_usage

from services.logging.plan import SECOND_NS
from services.logging.trigger import TriggerWindows, Window, WINDOW_NS


@dataclass(frozen=True)
class RetentionProfile:
    bytes: int
    bytes_per_second: int
    event_slots: int

    @classmethod
    def admit(cls, definition, parent):
        keys = {'bytes', 'bytes_per_second', 'event_slots'}
        if not isinstance(definition, dict) or set(definition) != keys:
            raise ValueError('Invalid host retention profile')
        if any(type(n) is not int or n <= 0 for n in definition.values()):
            raise ValueError('Invalid host retention capacity')
        profile = cls(**definition)
        if (profile.bytes > disk_usage(parent).free or profile.bytes > 2**40
                or profile.bytes < 62 * profile.bytes_per_second or profile.event_slots > 16):
            raise ValueError('Insufficient rolling retention reservation')
        return profile


@dataclass(frozen=True)
class RetentionRequest:
    operation: str
    event: str
    timestamp_ns: int
    rule: str | None = None


class Retention:
    def __init__(self, profile, started_ns):
        self.profile = profile
        self.started_ns = started_ns
        self.latest_ns = started_ns
        self.status = {'retained_bytes': 0, 'retained_segments': 0, 'events': {}}
        self.last_operation = None

    @staticmethod
    def _overlaps(entry, start, end):
        return entry['end_ns'] >= start and entry['start_ns'] <= end

    def request(self, manifest, request):
        retention = manifest['retention']
        events = retention['events']
        timestamp = request.timestamp_ns
        event = events.get(request.event)
        if request.operation == 'release':
            if event is None or event['released']:
                raise ValueError('Unknown or released retention event')
            event['released'] = True
            return
        if timestamp < self.started_ns:
            raise ValueError('Trigger predates recording session')
        if event is not None and (event['released'] or timestamp > event['end_ns']):
            raise ValueError('Use a new event identity for a disjoint trigger')
        if event is None and len(events) >= self.profile.event_slots:
            raise ValueError('Trigger event reservation exhausted')
        if event is not None and len(event['triggers_ns']) >= 32:
            raise ValueError('Retrigger history reservation exhausted')
        start = event['start_ns'] if event else timestamp - WINDOW_NS
        end = timestamp + WINDOW_NS
        entries = manifest['segments']
        pinned = [item for item in entries if any(
            not prior['released'] and self._overlaps(item, prior['start_ns'], prior['end_ns'])
            for prior in events.values()
        ) or self._overlaps(item, start, end)]
        future_end = max([end, *(item['end_ns'] for item in events.values() if not item['released'])])
        # Conservatively charge all pinned artifacts and future seconds plus
        # 62 buckets of rolling/rotation headroom. Overlap is charged once
        # among committed pins. The future/rolling overlap is double charged.
        buckets = max(0, future_end // SECOND_NS - self.latest_ns // SECOND_NS + 1)

        retained_since = min((item['start_ns'] for item in entries
                              if self._overlaps(item, start, timestamp)), default=timestamp)
        available_from = max(start, retained_since, self.started_ns)

        def reserve(_):
            return (sum(item['size'] for item in pinned)
                    + (62 + buckets) * self.profile.bytes_per_second <= self.profile.bytes)

        ranges = TriggerWindows(1)
        if event:
            ranges.windows = (Window(event['start_ns'], event['end_ns']),)
        ranges.trigger(timestamp, min(available_from, timestamp), reserve)
        window = ranges.windows[0]
        if event is None:
            event = events[request.event] = {'start_ns': window.start_ns, 'available_from_ns': available_from,
                                              'end_ns': window.end_ns, 'triggers_ns': [], 'released': False}
        event['end_ns'] = window.end_ns
        event['triggers_ns'].append(timestamp)
        if request.rule:
            event['rule'] = request.rule

    def commit(self, manifest, entry, start_ns, end_ns, size):
        if not self.started_ns <= start_ns <= end_ns or end_ns < self.latest_ns:
            raise ValueError('Nonmonotonic retention segment time')
        retention = manifest['retention']
        entries = manifest['segments']
        bucket = end_ns // SECOND_NS
        same_bucket = [item for item in entries if item['end_ns'] // SECOND_NS == bucket]
        if len(same_bucket) >= 16 or size + sum(item['size'] for item in same_bucket) > self.profile.bytes_per_second:
            raise ValueError('Retention segment burst exceeded admitted profile')
        entry.update(start_ns=start_ns, end_ns=end_ns, size=size)
        current = [*entries, entry]
        removed = self.trim(manifest, current, end_ns)
        self.latest_ns = end_ns
        return removed

    def trim(self, manifest, entries, end_ns):
        retention = manifest['retention']
        events = retention['events']
        cutoff = end_ns - WINDOW_NS
        keep, removed = [], []
        for item in entries:
            pinned = any(not event['released'] and self._overlaps(item, event['start_ns'], event['end_ns'])
                         for event in events.values())
            (keep if pinned or item['end_ns'] >= cutoff else removed).append(item)
        size = sum(item['size'] for item in keep)
        if size > self.profile.bytes or len(keep) > 16_384:
            raise ValueError('Retained segment storage exhausted')
        manifest['segments'] = keep
        retention['evicted_segments'] += len(removed)
        retention['retained_bytes'] = size
        retention['confirmed_through_ns'] = end_ns
        for event in events.values():
            if event['released']:
                event.update(status='RELEASED', segments=[])
                continue
            event['segments'] = [item['name'] for item in keep
                                 if self._overlaps(item, event['start_ns'], event['end_ns'])]
            event['available_through_ns'] = min(end_ns, event['end_ns'])
            event['status'] = ('COLLECTING' if end_ns < event['end_ns'] else
                               'MISSING_PREHISTORY' if event['available_from_ns'] > event['start_ns'] else 'AVAILABLE')
        return removed

    def update_status(self, manifest):
        retention = manifest['retention']
        self.status = {'retained_bytes': retention['retained_bytes'],
                       'retained_segments': len(manifest['segments']),
                       'evicted_segments': retention['evicted_segments'],
                       'confirmed_through_ns': retention['confirmed_through_ns'],
                       'events': {key: event.copy() for key, event in retention['events'].items()}}
