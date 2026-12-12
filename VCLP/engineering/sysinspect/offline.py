"""Bounded scalar and observed-record queries over the independent MDF reader."""

from dataclasses import dataclass
from fractions import Fraction

from engineering.ui.chart_analysis import cursor_sample, range_statistics
from engineering.ui.time_window import Point, TimeWindow, finite


@dataclass(frozen=True)
class Channel:
    name: str
    group: int
    index: int


def channels(path):
    from asammdf import MDF
    with MDF(path) as file:
        return [Channel(channel.name, group, index)
                for group, info in enumerate(file.groups)
                for index, channel in enumerate(info.channels)
                if file.masters_db.get(group) != index]


def _integer_conversion(metadata):
    from asammdf.blocks import v4_constants as constants
    conversion = metadata.conversion
    if conversion is None or conversion.conversion_type == constants.CONVERSION_TYPE_NON:
        return None
    if conversion.conversion_type != constants.CONVERSION_TYPE_LIN:
        raise ValueError(f'Exact integer conversion is unavailable for {metadata.name}')
    return Fraction(conversion.a), Fraction(conversion.b)


def _scaled(value, conversion):
    if conversion is None:
        return value
    scale, offset = conversion
    return value * scale + offset


def _timing(file, channel):
    from asammdf.blocks import v4_constants as constants
    group = channel.group
    names = {metadata.name: index for index, metadata in enumerate(file.groups[group].channels)}
    companions = {suffix: names.get(f'{channel.name}.{suffix}') for suffix in
                  ('DispatchNs', 'Quality', 'Commit', 'Type')}
    if all(index is not None for index in companions.values()):
        # The committed VCLP writer records exact dispatch time and validity
        # in companion channels in the same group as the physical signal.
        return group, companions['DispatchNs'], (Fraction(1, 10**9), 0), companions['Quality']
    if file.groups[group].channel_group.flags & constants.FLAG_CG_REMOTE_MASTER:
        group = file.groups[group].channel_group.cg_master_index
    index = file.masters_db.get(group)
    if index is None:
        raise ValueError('This MDF group has no recorded time master')
    metadata = file.groups[group].channels[index]
    if metadata.sync_type != constants.SYNC_TYPE_TIME:
        raise ValueError('This MDF group does not use a time-domain master')
    if metadata.data_type in constants.SIGNED_INT | {constants.DATA_TYPE_UNSIGNED_INTEL,
                                                     constants.DATA_TYPE_UNSIGNED_MOTOROLA}:
        return group, index, _integer_conversion(metadata), None
    return group, None, None, None


def _observations(path, channel, window):
    from asammdf import MDF
    with MDF(path) as file:
        group, master, time_conversion, quality = _timing(file, channel)
        metadata = file.groups[channel.group].channels[channel.index]
        count = file.groups[channel.group].channel_group.cycles_nr
        for offset in range(0, count, 8192):
            args = dict(record_offset=offset, record_count=min(8192, count - offset),
                        ignore_invalidation_bits=True)
            signal = file.get(group=channel.group, index=channel.index, raw=True, **args)
            if signal.samples.ndim != 1 or signal.samples.dtype.kind not in 'biuf':
                raise ValueError('Display requires a scalar numerical channel')
            conversion = _integer_conversion(metadata) if signal.samples.dtype.kind in 'biu' else None
            values = signal.samples
            if signal.samples.dtype.kind == 'f' and metadata.conversion is not None:
                values = metadata.conversion.convert(values)
                if values.dtype.kind not in 'biuf':
                    raise ValueError('Display requires a numerical channel conversion')
            stamps = signal.timestamps if master is None else file.get(
                group=group, index=master, raw=True, samples_only=True, **args)[0]
            flags = None if quality is None else file.get(
                group=channel.group, index=quality, raw=True, samples_only=True, **args)[0]
            invalid = signal.invalidation_bits
            for index, (timestamp, sample) in enumerate(zip(stamps, values, strict=True)):
                stamp = _scaled(timestamp.item(), time_conversion)
                if not window.lower <= stamp <= window.upper:
                    continue
                value = sample.item()
                if (not finite(value) or invalid is not None and invalid[index]
                        or flags is not None and not int(flags[index]) & 1):
                    value = None
                else:
                    value = _scaled(int(value) if isinstance(value, bool) else value, conversion)
                yield Point(stamp, value, offset + index), signal.unit


def range_samples(path, channel, start, end):
    """Yield every observed scalar in the queried range in record order."""
    for point, _ in _observations(path, channel, TimeWindow(start, end)):
        yield point


def analyse_range(path, selected, window):
    return range_statistics({channel: range_samples(path, channel, window.lower, window.upper)
                             for channel in selected}, window.lower, window.upper)


def inspect_cursor(path, selected, window, stamp):
    return {channel: cursor_sample(range_samples(path, channel, window.lower, window.upper), stamp)
            for channel in selected}


def display_series(path, channel, start, end, *, buckets=512):
    """Keep ordered extrema per time bucket, breaking traces at invalid data."""
    window = TimeWindow(start, end)
    if not 1 <= buckets <= 4096:
        raise ValueError('Invalid point budget')
    extrema = {}
    gaps = set()
    unit = ''
    for point, unit in _observations(path, channel, window):
        key = min(buckets - 1, int((point.stamp - start) * buckets / (end - start)))
        if point.value is None:
            gaps.add(key)
            continue
        low, high = extrema.get(key, (point, point))
        extrema[key] = (point if point.value < low.value else low, point if point.value > high.value else high)
    points = []
    for key in sorted(extrema.keys() | gaps):
        if key in gaps:
            points.append((window.stamp(Fraction(key, buckets)), float('nan')))
        if key in extrema:
            for point in sorted(set(extrema[key]), key=lambda value: value.record):
                points.append((point.stamp, point.value))
                if key in gaps:
                    points.append((point.stamp, float('nan')))
    return unit, points
