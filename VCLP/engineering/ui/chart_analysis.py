"""Statistics on original timestamped measurements and cursor observations.

Adapted from ClusterManager cluster_manager/chart_analysis.py at
f3cbf1a75549f68ec392381976df2f613d8dfae4 under the owner's reuse approval.
"""

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from engineering.ui.time_window import finite


def cursor_sample(points, stamp, gap=None):
    """Return the last observed record at/before the cursor, including invalidity."""
    closest = None
    for point in points:
        if point.stamp <= stamp and (closest is None or point.stamp >= closest.stamp):
            closest = point
    if closest is not None and (gap is None or stamp - closest.stamp <= gap):
        return closest
    return None


def _root(value):
    return (Decimal(value.numerator) / Decimal(value.denominator)).sqrt()


@dataclass
class _Moments:
    """Exact binary moments with one common exponent and no sample buffer."""

    shift: int = 0
    total: int = 0
    squares: int = 0

    def add(self, value):
        numerator, denominator = value.as_integer_ratio()
        shift = denominator.bit_length() - 1
        if shift > self.shift:
            extra = shift - self.shift
            self.total <<= extra
            self.squares <<= 2 * extra
            self.shift = shift
        numerator <<= self.shift - shift
        self.total += numerator
        self.squares += numerator * numerator


def range_statistics(series, a, b):
    """Scan each iterable once and count every record, including equal stamps."""
    if not finite(a) or not finite(b):
        raise ValueError('Invalid selection')
    lower, upper = sorted((a, b))
    return {name: _statistics(points, lower, upper) for name, points in series.items()}


def _statistics(points, lower, upper):
    count = missing = 0
    first = last = minimum = maximum = None
    moments = _Moments()
    for point in points:
        if not lower <= point.stamp <= upper:
            continue
        value = point.value
        if value is None:
            missing += 1
            continue
        if count == 0:
            first = last = point.stamp
            minimum = maximum = value
        else:
            first, last = min(first, point.stamp), max(last, point.stamp)
            minimum, maximum = min(minimum, value), max(maximum, value)
        count += 1
        moments.add(value)
    statistics = dict(count=count, missing=missing, first=first, last=last,
                      minimum=minimum, maximum=maximum, average=None, rms=None, stddev=None, span=None)
    if count:
        total, squares, shift = moments.total, moments.squares, moments.shift
        mean = Fraction(total, count << shift)
        rms = _root(Fraction(squares, count << (2 * shift)))
        variance = Fraction(count * squares - total * total, count * count << (2 * shift))
        span = maximum - minimum if isinstance(maximum, int) and isinstance(minimum, int) else (
            Fraction(maximum) - Fraction(minimum))
        statistics.update(average=mean, rms=rms, stddev=_root(variance), span=span)
    return statistics
