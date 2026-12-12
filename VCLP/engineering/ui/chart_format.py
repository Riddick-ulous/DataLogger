"""Per-display axis settings adapted from ClusterManager chart_format.py.

Source revision f3cbf1a75549f68ec392381976df2f613d8dfae4.
"""

from dataclasses import dataclass
from fractions import Fraction

from engineering.ui.time_window import parse_number


@dataclass(frozen=True, slots=True)
class Axis:
    lower: Fraction | None = None
    upper: Fraction | None = None
    reference: Fraction | None = None

    @classmethod
    def parse(cls, lower, upper, reference):
        values = [parse_number(field) if field.strip() else None for field in (lower, upper, reference)]
        axis = cls(*values)
        if axis.lower is None and axis.upper is None:
            return axis
        if axis.lower is None or axis.upper is None or axis.lower >= axis.upper:
            raise ValueError('Enter both Y bounds in increasing order, or leave both blank for auto scale')
        if axis.reference is not None and not axis.lower <= axis.reference <= axis.upper:
            raise ValueError('Reference line must be within the fixed Y bounds')
        return axis

    def bounds(self, values):
        if self.lower is not None:
            return self.lower, self.upper
        low, high = map(Fraction, (min(values), max(values)))
        if self.reference is not None:
            low, high = min(low, self.reference), max(high, self.reference)
        return (low - Fraction(1, 2), high + Fraction(1, 2)) if low == high else (low, high)
