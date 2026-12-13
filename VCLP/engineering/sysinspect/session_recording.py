"""Index verified segments by recorded channel and time-domain identity."""

from dataclasses import dataclass, replace
from fractions import Fraction

from engineering.sysinspect.offline import Channel, _observations
from services.session.library import open_session


_CONTEXT = ('Boot0', 'Boot8', 'Domain', 'Epoch', 'Generation', 'Node', 'Core', 'Task', 'Type')


@dataclass(frozen=True)
class SessionChannel:
    name: str
    group: int
    index: int
    context: tuple


def _index(file, segment):
    for group, info in enumerate(file.groups):
        fields = {}
        for index, field in enumerate(info.channels):
            fields.setdefault(field.name, []).append(index)
        for index, field in enumerate(info.channels):
            if index == file.masters_db.get(group):
                continue
            context = (segment, group, index)
            base = field.name
            clock = 'CaptureNs' if f'{base}.CaptureNs' in fields else 'DispatchNs'
            names = [f'{base}.{suffix}' for suffix in (*_CONTEXT, clock)]
            if len(fields[base]) == 1 and all(len(fields.get(name, ())) == 1 for name in names):
                signature = None
                first = last = None
                for offset in range(0, info.channel_group.cycles_nr, 8192):
                    values = [file.get(group=group, index=fields[name][0], raw=True, samples_only=True,
                                       record_offset=offset, record_count=8192)[0] for name in names]
                    cohort, stamps = values[:-1], values[-1]
                    if not len(stamps) or any(column.dtype.kind not in 'iu' for column in values):
                        signature = None
                        break
                    candidate = tuple(int(column[0]) for column in cohort)
                    if ((signature is not None and candidate != signature)
                            or any(not (column == value).all() for column, value in zip(cohort, candidate))
                            or (last is not None and int(stamps[0]) < last)
                            or (stamps[1:] < stamps[:-1]).any()):
                        signature = None
                        break
                    signature = candidate
                    first = int(stamps[0]) if first is None else first
                    last = int(stamps[-1])
                if signature is not None:
                    context = (signature, field.unit, field.data_type, field.bit_count)
                    yield Channel(base, group, index), context, (first, last)
                else:
                    yield Channel(base, group, index), None, None
                continue
            yield Channel(base, group, index), context, None


class SessionRecording:
    def __init__(self, path):
        from asammdf import MDF
        self.session = open_session(path)
        self.name = f'{self.session.root.name} · {self.session.status}'
        self.parts = {}
        self.unavailable = []
        indexed = {}
        if 'catalog_error' in self.session.scan:
            raise ValueError('Session Catalog is unavailable or corrupted')
        for entry in sorted(self.session.manifest['segments'], key=lambda row: row['name']):
            if entry['name'] not in self.session.scan['complete']:
                continue
            segment = int(entry['name'][8:14])
            with MDF(self.session.segment(entry), process_bus_logging=False) as file:
                for channel, context, span in _index(file, segment):
                    if context is None:
                        self.unavailable.append((entry['name'], channel.name))
                        continue
                    if 'plan_sha256' in entry:
                        context = (segment, *context)
                    key = (channel.name, context)
                    previous = indexed.get(key)
                    if previous is not None and span is not None and span[0] < previous[1]:
                        key = (channel.name, (segment, *context))
                    if key not in indexed:
                        track = SessionChannel(channel.name, segment, len(self.parts), key[1])
                        self.parts[track] = []
                    else:
                        track = indexed[key][0]
                    self.parts[track].append((segment, entry, channel, span))
                    indexed[key] = (track, span[1] if span else None)

    def observations(self, channel, window):
        prior_segment = None
        for segment, entry, local, span in self.parts[channel]:
            if span and (Fraction(span[0], 10**9) > window.upper or Fraction(span[1], 10**9) < window.lower):
                continue
            first = True
            for point, unit in _observations(self.session.segment(entry), local, window):
                gap = first and prior_segment is not None and segment != prior_segment + 1
                yield replace(point, record=(segment << 64) | point.record,
                              break_before=point.break_before or gap), unit
                first = False
            if not first:
                prior_segment = segment

    def event_records(self):
        """Yield verified Core V1 event and anchor payloads with segment identity."""
        from asammdf import MDF
        from core.diagnostics.events import RECORD
        for entry in self.session.manifest['segments']:
            if entry['name'] not in self.session.scan['complete']:
                continue
            with MDF(self.session.segment(entry), process_bus_logging=False) as file:
                for name in ('System.Event.RecordV1', 'Calibration.SegmentAnchor.RecordV1'):
                    for group, index in file.whereis(name):
                        count = file.groups[group].channel_group.cycles_nr
                        for offset in range(0, count, 8192):
                            values, _ = file.get(group=group, index=index, raw=True, samples_only=True,
                                                 record_offset=offset, record_count=min(8192, count - offset))
                            for value in values:
                                payload = bytes(value)
                                if len(payload) != RECORD.size or payload[0] != 1:
                                    raise ValueError('Invalid Core V1 event artifact')
                                yield entry['name'], name, payload

    def dataset_revisions(self):
        """Yield the referenced, hash-verified dataset and its source context."""
        from core.diagnostics.events import RECORD
        for segment, name, payload in self.event_records():
            _, _, kind, _, _, generation, epoch, first, sequence, boot, domain, _, _, _, _, subject, digest, *_ = RECORD.unpack(payload)
            if kind in (13, 16):
                yield (segment, name, boot.hex(), domain, epoch, generation, subject.hex(), first, sequence,
                       digest.hex(), self.session.dataset(digest.hex()))

    def lookup_records(self):
        """Actual diagnostic samples from the Python MDF lookup channel group."""
        from struct import unpack
        from asammdf import MDF
        prefix = 'Calibration.Lookup.'
        names = ('Binding', 'Ordinal', 'ReleaseStatus', 'ReleaseSequence')
        for entry in self.session.manifest['segments']:
            if entry['name'] not in self.session.scan['complete']:
                continue
            with MDF(self.session.segment(entry), process_bus_logging=False) as file:
                for group, index in file.whereis(prefix + 'RecordV1'):
                    companions = [[i for g, i in file.whereis(prefix + name) if g == group] for name in names]
                    if any(len(indices) != 1 for indices in companions):
                        raise ValueError('Historical lookup group lacks unique provenance channels')
                    count = file.groups[group].channel_group.cycles_nr
                    for offset in range(0, count, 8192):
                        args = dict(group=group, record_offset=offset, record_count=min(8192, count - offset), raw=True)
                        signal = file.get(index=index, **args)
                        metadata = [file.get(index=idx, samples_only=True, **args)[0] for (idx,) in companions]
                        for time, data, binding, ordinal, status, release in zip(
                                signal.timestamps, signal.samples, *metadata, strict=True):
                            revision, x, y, tx, ty, result, x0, x1, y0, y1, flags, instance = unpack('<32s5d6I', bytes(data))
                            yield {'segment': entry['name'], 'mdf_seconds': float(time), 'revision': revision.hex(),
                                   'inputs': [x, y], 'weights': [tx, ty], 'result': result, 'cells': [x0, x1, y0, y1],
                                   'flags': flags, 'instance': instance, 'binding': int(binding), 'ordinal': int(ordinal),
                                   'release_status': int(status), 'release': int(release),
                                   'interpolation': 'application-reported' if flags & 16 else 'standard'}



def clock_identity(channel):
    """Match only known boot/domain/epoch coordinates or a single segment."""
    if not isinstance(channel, SessionChannel):
        return None
    if isinstance(channel.context[0], tuple):
        return channel.context[0][:4]
    return (channel.group, channel.context[1])
