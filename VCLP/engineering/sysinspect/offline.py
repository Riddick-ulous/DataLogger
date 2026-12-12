"""Bounded scalar display queries over the existing independent MDF reader."""

from dataclasses import dataclass
from math import isfinite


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


def _scalar_chunks(path, channel):
    from asammdf import MDF
    with MDF(path) as file:
        count = file.groups[channel.group].channel_group.cycles_nr
        for offset in range(0, count, 8192):
            signal = file.get(group=channel.group, index=channel.index, record_offset=offset,
                              record_count=min(8192, count - offset), ignore_invalidation_bits=True)
            if signal.samples.ndim != 1 or signal.samples.dtype.kind not in "biuf":
                raise ValueError("display requires a scalar numerical channel")
            yield offset, signal


def _window_rows(signal, start, end):
    invalid = signal.invalidation_bits
    for index, (timestamp, sample) in enumerate(zip(signal.timestamps, signal.samples, strict=True)):
        stamp = float(timestamp)
        if start <= stamp <= end:
            value = sample.item()
            if isinstance(value, bool):
                value = int(value)
            if not isfinite(value) or (invalid is not None and invalid[index]):
                value = None
            yield index, stamp, value


def range_samples(path, channel, start, end, *, limit=65536):
    """Yield every observed scalar in the queried range, or reject above budget."""
    if not isfinite(start) or not isfinite(end) or not start < end or not 1 <= limit <= 65536:
        raise ValueError("invalid analysis range or sample budget")
    count = 0
    for _, signal in _scalar_chunks(path, channel):
        for _, stamp, value in _window_rows(signal, start, end):
            count += 1
            if count > limit:
                raise ValueError("Analysis range exceeds sample budget. Select a shorter range.")
            yield stamp, value


def display_series(path, channel, start, end, *, buckets=512):
    """Keep ordered extrema per time bucket without altering source samples."""
    if not isfinite(start) or not isfinite(end) or not start < end or not 1 <= buckets <= 4096:
        raise ValueError("invalid display range or point budget")
    extrema = {}
    gaps = set()
    unit = ""
    for offset, signal in _scalar_chunks(path, channel):
        unit = signal.unit
        for index, timestamp, sample in _window_rows(signal, start, end):
            key = min(buckets - 1, int((timestamp - start) / (end - start) * buckets))
            if sample is None:
                gaps.add(key)
                continue
            point = (timestamp, sample, offset + index)
            low, high = extrema.get(key, (point, point))
            extrema[key] = (point if sample < low[1] else low, point if sample > high[1] else high)
    points = []
    for key in sorted(extrema.keys() | gaps):
        if key in gaps:
            points.append((start + key * (end - start) / buckets, float("nan")))
        if key in extrema:
            for timestamp, sample, _ in sorted(set(extrema[key]), key=lambda value: value[2]):
                points.append((timestamp, sample))
                if key in gaps:
                    points.append((timestamp, float("nan")))
    return unit, points
