"""One writer-owned retention policy over the authoritative session manifest."""
from dataclasses import dataclass
from typing import ClassVar
from shutil import disk_usage
from threading import RLock
from time import monotonic_ns
from uuid import uuid4

from services.logging.plan import SECOND_NS
from services.logging.trigger import TriggerWindows, Window, WINDOW_NS


@dataclass(frozen=True)
class RetentionProfile:
    bytes: int
    bytes_per_second: int
    event_slots: int

    # Catalog and immutable datasets are pinned for the whole host session.
    artifact_bytes: ClassVar[int] = 2 * 1024 * 1024
    # Space for manifest replacement plus the next pending segment.
    manifest_bytes: ClassVar[int] = 18 * 1024 * 1024

    @classmethod
    def parse(cls, definition):
        keys = {'bytes', 'bytes_per_second', 'event_slots'}
        if not isinstance(definition, dict) or set(definition) != keys:
            raise ValueError('Invalid host retention profile')
        if any(type(n) is not int or n <= 0 for n in definition.values()):
            raise ValueError('Invalid host retention capacity')
        profile = cls(**definition)
        if (profile.bytes > 2**40 or profile.bytes < 62 * profile.bytes_per_second or profile.event_slots > 16):
            raise ValueError('Insufficient rolling retention reservation')
        return profile

    @classmethod
    def admit(cls, definition, parent):
        profile = cls.parse(definition)
        if (profile.bytes + profile.bytes_per_second + profile.artifact_bytes + profile.manifest_bytes
                > disk_usage(parent).free):
            raise ValueError('Insufficient rolling retention reservation')
        return profile


@dataclass(frozen=True)
class RetentionRequest:
    operation: str
    event: str
    timestamp_ns: int
    rule: str | None = None


class Retention:
    def __init__(self, profile, started_ns, *, segment_key='segments'):
        self.profile = profile
        self.started_ns = started_ns
        self.latest_ns = started_ns
        self.segment_key = segment_key
        self.stream_progress = {}
        self.stream_idle_through = {}
        self.status = {'retained_bytes': 0, 'retained_segments': 0, 'events': {}}
        self.last_operation = None
        self.reader_lock = RLock()
        self.readers = {}

    def _segments(self, manifest):
        return manifest.setdefault(self.segment_key, [])

    def register_stream(self, manifest, stream_id):
        """Admit one independent stream into the common retention frontier."""
        if not isinstance(stream_id, str) or not stream_id or len(stream_id) > 128:
            raise ValueError('Invalid retention stream identity')
        progress = manifest.setdefault('retention', {}).setdefault('stream_progress', {})
        if stream_id not in progress:
            progress[stream_id] = self.started_ns
        self.stream_progress = dict(progress)
        idle = manifest.setdefault('retention', {}).setdefault('stream_idle_through', {})
        self.stream_idle_through = dict(idle)
        self.latest_ns = self._frontier()

    def advance_stream(self, manifest, stream_id, through_ns, *, idle=False, fence=None):
        """Confirm a stream is complete through time, including an explicit idle interval."""
        if (stream_id not in self.stream_progress or type(through_ns) is not int or
                through_ns < self.stream_progress[stream_id]):
            raise ValueError('Invalid or nonmonotonic retention stream watermark')
        if idle:
            if (not isinstance(fence, dict) or fence.get('stream_id') != stream_id or
                    fence.get('through_ns') != through_ns or
                    type(fence.get('producer_sequence')) is not int or
                    type(fence.get('persisted_sequence')) is not int or
                    fence['producer_sequence'] != fence['persisted_sequence'] or
                    fence.get('pending_records') != 0):
                raise ValueError('Idle retention watermark lacks a completed producer/persistence fence')
        retention = manifest.setdefault('retention', {})
        self.stream_progress[stream_id] = through_ns
        retention.setdefault('stream_progress', {})[stream_id] = through_ns
        if idle:
            self.stream_idle_through[stream_id] = through_ns
            retention.setdefault('stream_idle_through', {})[stream_id] = through_ns
            retention.setdefault('stream_idle_fences', {})[stream_id] = dict(fence)
        self.latest_ns = self._frontier()
        retention['confirmed_through_ns'] = self.latest_ns
        return self.latest_ns

    def _frontier(self):
        return min(self.stream_progress.values(), default=self.latest_ns)

    def _reader_pins(self):
        now = monotonic_ns()
        for token, (deadline, _) in tuple(self.readers.items()):
            if deadline <= now:
                del self.readers[token]
        return {name for _, names in self.readers.values() for name in names}

    def admit_reader(self, manifest, *, ttl_ns=120 * SECOND_NS):
        with self.reader_lock:
            pinned = self._reader_pins()
            entries = self._segments(manifest)
            if not entries or len(entries) > 4096 or len(self.readers) >= 2:
                raise ValueError('Active snapshot outside reader admission')
            names = frozenset(entry['name'] for entry in entries)
            if not self._fits(manifest, entries, pinned | names):
                raise ValueError('Reader pin storage reservation exhausted')
            token = uuid4().hex
            self.readers[token] = (monotonic_ns() + ttl_ns, names)
            return token

    def reader_valid(self, token):
        with self.reader_lock:
            self._reader_pins()
            return token in self.readers

    def release_reader(self, token):
        with self.reader_lock:
            self.readers.pop(token, None)

    def _fits(self, manifest, entries, reader_pins, *, start=None, end=None):
        events = [event for event in manifest['retention']['events'].values() if not event['released']]
        pinned = [item for item in entries if item['name'] in reader_pins or any(
            self._overlaps(item, event['start_ns'], event['end_ns']) for event in events
        ) or (start is not None and self._overlaps(item, start, end))]
        ends = [event['end_ns'] for event in events]
        if end is not None:
            ends.append(end)
        buckets = max(0, max(ends) // SECOND_NS - self.latest_ns // SECOND_NS + 1) if ends else 0
        return (sum(item['size'] for item in pinned)
                + (62 + buckets) * self.profile.bytes_per_second <= self.profile.bytes)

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
        if event is not None and (event['released'] or timestamp > event['end_ns']
                                  or timestamp < event['triggers_ns'][-1]):
            raise ValueError('Use a new event identity for a disjoint trigger')
        if event is not None and timestamp == event['triggers_ns'][-1]:
            return
        if event is None and len(events) >= self.profile.event_slots:
            raise ValueError('Trigger event reservation exhausted')
        if event is not None and len(event['triggers_ns']) >= 32:
            raise ValueError('Retrigger history reservation exhausted')
        start = event['start_ns'] if event else timestamp - WINDOW_NS
        end = timestamp + WINDOW_NS
        entries = self._segments(manifest)
        # A segment from one stream cannot prove that other admitted streams
        # were retained. Sparse event streams can prove an empty interval only
        # through an explicit owner watermark.
        available = []
        progress = retention.get('stream_progress', {})
        for stream_id, stream_start in progress.items():
            first = min((item['start_ns'] for item in entries
                         if item.get('stream_id') == stream_id and
                         self._overlaps(item, start, timestamp)), default=None)
            if first is not None:
                available.append(max(start, first, self.started_ns))
            elif self.stream_idle_through.get(stream_id, -1) >= timestamp:
                available.append(max(start, self.started_ns))
            else:
                available.append(max(timestamp, stream_start, self.started_ns))
        if not available:
            available.append(max(start, self.started_ns))
        available_from = max(available)

        def reserve(_):
            return self._fits(manifest, entries, self._reader_pins(), start=start, end=end)

        ranges = TriggerWindows(1)
        if event:
            ranges.windows = (Window(event['start_ns'], event['end_ns']),)
        ranges.trigger(timestamp, min(available_from, timestamp), reserve)
        window = ranges.windows[0]
        if event is None:
            event = events[request.event] = {'start_ns': window.start_ns, 'available_from_ns': available_from,
                                              'end_ns': window.end_ns, 'triggers_ns': [], 'released': False,
                                              'status': 'COLLECTING'}
        event['end_ns'] = window.end_ns
        event['triggers_ns'].append(timestamp)
        if request.rule:
            event['rule'] = request.rule

    def commit(self, manifest, entry, start_ns, end_ns, size, *, stream_id=None):
        if not self.started_ns <= start_ns <= end_ns:
            raise ValueError('Nonmonotonic retention segment time')
        stream_id = stream_id or 'legacy'
        if stream_id not in self.stream_progress:
            self.register_stream(manifest, stream_id)
        if end_ns < self.stream_progress[stream_id]:
            raise ValueError('Nonmonotonic retention segment time for stream')
        entries = self._segments(manifest)
        bucket = end_ns // SECOND_NS
        same_bucket = [item for item in entries if item['end_ns'] // SECOND_NS == bucket]
        duration_ns = max(1, end_ns - start_ns + 1)
        duration_seconds = max(1, (duration_ns + SECOND_NS - 1) // SECOND_NS)
        bucket_seconds = max([duration_seconds, *(item.get('duration_seconds', 1)
                                                  for item in same_bucket)])
        if (len(same_bucket) >= 16 or
                size + sum(item['size'] for item in same_bucket) >
                self.profile.bytes_per_second * bucket_seconds):
            raise ValueError('Retention segment burst exceeded admitted profile')
        entry.update(start_ns=start_ns, end_ns=end_ns, size=size, stream_id=stream_id,
                     duration_seconds=duration_seconds)
        current = [*entries, entry]
        previous_progress = self.stream_progress[stream_id]
        previous_frontier = self.latest_ns
        self.stream_progress[stream_id] = end_ns
        manifest.setdefault('retention', {}).setdefault('stream_progress', {})[stream_id] = end_ns
        self.latest_ns = self._frontier()
        try:
            removed = self.trim(manifest, current, self.latest_ns)
        except BaseException:
            self.stream_progress[stream_id] = previous_progress
            manifest.setdefault('retention', {}).setdefault('stream_progress', {})[stream_id] = previous_progress
            self.latest_ns = previous_frontier
            raise
        return removed

    def trim(self, manifest, entries, end_ns):
        retention = manifest['retention']
        events = retention['events']
        cutoff = end_ns - WINDOW_NS
        keep, removed = [], []
        reader_pins = self._reader_pins()
        for item in entries:
            pinned = (bool(item.get('session_dependency')) or
                      any(not event['released'] and self._overlaps(item, event['start_ns'], event['end_ns'])
                          for event in events.values()))
            (keep if pinned or item['name'] in reader_pins or item['end_ns'] >= cutoff else removed).append(item)
        size = sum(item['size'] for item in keep)
        if size > self.profile.bytes or len(keep) > 4_096:
            raise ValueError('Retained segment storage exhausted')
        manifest[self.segment_key] = keep
        retention['evicted_segments'] += len(removed)
        retention['retained_bytes'] = size
        retention['confirmed_through_ns'] = end_ns
        retention['stream_progress'] = dict(self.stream_progress)
        retention['stream_idle_through'] = dict(self.stream_idle_through)
        retention['stream_idle_fences'] = dict(retention.get('stream_idle_fences', {}))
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
                       'retained_segments': len(self._segments(manifest)),
                       'evicted_segments': retention['evicted_segments'],
                       'confirmed_through_ns': retention['confirmed_through_ns'],
                       'stream_progress': dict(retention.get('stream_progress', {})),
                       'events': {key: event.copy() for key, event in retention['events'].items()}}
