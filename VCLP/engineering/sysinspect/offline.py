"""Bounded scalar and observed-record queries over the independent MDF reader."""

from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor

from engineering.ui.chart_analysis import cursor_sample, range_statistics
from engineering.ui.time_window import Point, TimeWindow, finite


MAX_RECORDS_PER_READ = 8192
RECORD_BYTES_PER_READ = 4 * 1024 * 1024


@dataclass(frozen=True)
class Channel:
    name: str
    group: int
    index: int


def channels(path):
    if hasattr(path, "observations"):
        return list(path.parts)
    from asammdf import MDF
    with MDF(path, process_bus_logging=False) as file:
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
    suffixes = ('Quality', 'Commit', 'Type', 'Boot0', 'Boot8', 'CaptureDroppedBefore')
    prefix = channel.name
    while prefix:
        dispatch = names.get(f'{prefix}.DispatchNs')
        if dispatch is not None and prefix in names and all(f'{prefix}.{suffix}' in names for suffix in suffixes):
            dispatch = names.get(f'{prefix}.CaptureNs', dispatch)
            # The committed VCLP writer records exact capture time and validity
            # in companion channels. Other fields in that group share its time
            # master, but validity only applies to the matching physical signal.
            if channel.name == prefix:
                return (group, dispatch, (Fraction(1, 10**9), 0), names[f'{prefix}.Quality'],
                        names[f'{prefix}.CaptureDroppedBefore'])
            return group, dispatch, (Fraction(1, 10**9), 0), None, None
        prefix = prefix.rpartition('.')[0]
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
        return group, index, _integer_conversion(metadata), None, None
    return group, None, None, None, None


def _selected_records(stamps, conversion, window):
    if stamps.dtype.kind not in 'iu':
        return range(len(stamps))
    from numpy import flatnonzero, iinfo

    scale, offset = conversion or (1, 0)
    if scale == 0:
        return range(len(stamps)) if window.lower <= offset <= window.upper else ()
    a = (Fraction(window.lower) - offset) / scale
    b = (Fraction(window.upper) - offset) / scale
    dtype = stamps.dtype
    bounds = iinfo(dtype)
    lower, upper = max(bounds.min, ceil(min(a, b))), min(bounds.max, floor(max(a, b)))
    if lower > upper:
        return ()
    return flatnonzero((stamps >= dtype.type(lower)) & (stamps <= dtype.type(upper)))


def _observations(path, channel, window):
    if hasattr(path, "observations"):
        yield from path.observations(channel, window)
        return
    from asammdf import MDF
    with MDF(path, process_bus_logging=False) as file:
        group, master, time_conversion, quality, capture_loss = _timing(file, channel)
        metadata = file.groups[channel.group].channels[channel.index]
        groups = [file.groups[index].channel_group for index in {channel.group, group}]
        record_bytes = max(item.samples_byte_nr + item.invalidation_bytes_nr for item in groups)
        chunk_size = max(1, min(MAX_RECORDS_PER_READ, RECORD_BYTES_PER_READ // max(1, record_bytes)))
        count = file.groups[channel.group].channel_group.cycles_nr
        for offset in range(0, count, chunk_size):
            args = dict(record_offset=offset, record_count=min(chunk_size, count - offset),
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
            if len(stamps) != len(values):
                raise ValueError('MDF time master and signal length differ')
            selected = _selected_records(stamps, time_conversion, window)
            if not len(selected):
                continue
            flags = None if quality is None else file.get(
                group=channel.group, index=quality, raw=True, samples_only=True, **args)[0]
            losses = None if capture_loss is None else file.get(
                group=channel.group, index=capture_loss, raw=True, samples_only=True, **args)[0]
            invalid = signal.invalidation_bits
            unit = signal.unit
            if not unit and quality is None and time_conversion == (Fraction(1, 10**9), 0) and (
                    channel.name.endswith(('.SourceNs', '.DispatchNs'))):
                unit = 'ns'
            for record_index in selected:
                index = int(record_index)
                stamp = _scaled(stamps[index].item(), time_conversion)
                if not window.lower <= stamp <= window.upper:
                    continue
                value = values[index].item()
                quality_flags = int(flags[index]) if flags is not None else None
                if (not finite(value) or invalid is not None and invalid[index]
                        or quality_flags is not None and not quality_flags & 1):
                    value = None
                else:
                    value = _scaled(int(value) if isinstance(value, bool) else value, conversion)
                yield Point(stamp, value, offset + index, losses is not None and bool(losses[index]), quality_flags), unit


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
        if point.break_before:
            gaps.add(key)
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
