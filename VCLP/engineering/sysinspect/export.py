"""Full-resolution scalar export using the same verified observation reader."""

import csv
from fractions import Fraction
from pathlib import Path

from engineering.sysinspect.offline import range_samples
from engineering.sysinspect.session_recording import SessionChannel


def export_csv(source, channels, window, path):
    path = Path(path)
    stream = path.open('x', encoding='utf-8', newline='')
    try:
        with stream:
            writer = csv.writer(stream)
            writer.writerow(('channel', 'group', 'index', 'record', 'seconds_numerator', 'seconds_denominator',
                             'value', 'valid', 'quality_flags', 'gap_before', 'source_context'))
            count = 0
            for channel in channels:
                context = channel.context if isinstance(channel, SessionChannel) else ''
                for point in range_samples(source, channel, window.lower, window.upper):
                    stamp = Fraction(point.stamp)
                    writer.writerow((channel.name, channel.group, channel.index, point.record, stamp.numerator,
                                     stamp.denominator, point.value, point.value is not None, point.quality,
                                     point.break_before, context))
                    count += 1
            return count
    except Exception:
        path.unlink()
        raise
