"""Shared observed points and time windows.

Adapted from ClusterManager cluster_manager/time_window.py and graph_model.py
at f3cbf1a75549f68ec392381976df2f613d8dfae4 under the owner's reuse approval.
"""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from math import isfinite


def finite(value):
    return isinstance(value, (int, Fraction)) or isinstance(value, float) and isfinite(value)


def format_number(value):
    if isinstance(value, Fraction):
        if value.denominator == 1:
            return str(value.numerator)
        return format(Decimal(value.numerator) / Decimal(value.denominator), '.24g')
    return str(value)


def parse_number(value):
    value = value.strip()
    if not value or len(value) > 128:
        raise ValueError('Enter a bounded numerical value')
    if '/' in value:
        try:
            return Fraction(value)
        except ZeroDivisionError as error:
            raise ValueError('Numerical denominator must be nonzero') from error
    try:
        decimal = Decimal(value)
    except InvalidOperation as error:
        raise ValueError('Enter a valid numerical value') from error
    if not decimal.is_finite() or abs(decimal.as_tuple().exponent) > 4096:
        raise ValueError('Numerical value exceeds the display range')
    return Fraction(decimal)


@dataclass(frozen=True, slots=True)
class Point:
    stamp: int | float | Fraction
    value: int | float | Fraction | None
    record: int | None = None
    break_before: bool = False
    quality: int | None = None

    def __post_init__(self):
        if not finite(self.stamp):
            raise ValueError('Invalid timestamp')
        if self.value is not None and not finite(self.value):
            raise ValueError('Invalid measurement')


@dataclass(frozen=True, slots=True)
class TimeWindow:
    lower: int | float | Fraction
    upper: int | float | Fraction

    def __post_init__(self):
        if not finite(self.lower) or not finite(self.upper) or self.lower >= self.upper:
            raise ValueError('Enter an increasing finite time range')

    @classmethod
    def parse(cls, lower, upper):
        return cls(parse_number(lower), parse_number(upper))

    def stamp(self, position):
        # Pixel coordinates are approximate. Window endpoints and their
        # differences stay in the coordinate system supplied by the source.
        return Fraction(self.lower) + (Fraction(self.upper) - Fraction(self.lower)) * Fraction(position)

    def pan(self, fraction):
        shift = self.stamp(fraction) - Fraction(self.lower)
        return TimeWindow(Fraction(self.lower) + shift, Fraction(self.upper) + shift)

    def zoom(self, fraction, scale):
        anchor = self.stamp(fraction)
        return TimeWindow(anchor + (Fraction(self.lower) - anchor) * scale,
                          anchor + (Fraction(self.upper) - anchor) * scale)
