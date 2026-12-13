"""WP3.03 bounded host trigger window calculation for the retention owner."""
from dataclasses import dataclass

from services.logging.plan import SECOND_NS


WINDOW_NS = 60 * SECOND_NS


@dataclass(frozen=True)
class Window:
    start_ns: int
    end_ns: int


class TriggerWindows:
    """Maintain the accepted union of live ranges for one retention owner."""

    def __init__(self, capacity):
        if type(capacity) is not int or capacity < 1:
            raise ValueError('Invalid trigger window capacity')
        self.capacity = capacity
        self.windows = ()

    def expire(self, through_ns):
        """Forget ranges after the owner has durably handled them."""
        self.windows = tuple(window for window in self.windows if window.end_ns > through_ns)

    def trigger(self, timestamp_ns, retained_since_ns, reserve):
        """Publish the new union only when its required resources are admitted.

        The caller supplies authoritative retention bounds. Negative starts
        retain the missing-coverage information for a trigger near boot.
        """
        if any(type(value) is not int or not 0 <= value < 2**64
               for value in (timestamp_ns, retained_since_ns)):
            raise ValueError('Invalid trigger time')
        proposed = Window(timestamp_ns - WINDOW_NS, timestamp_ns + WINDOW_NS)
        merged = []
        for item in sorted((*self.windows, proposed), key=lambda window: window.start_ns):
            if merged and item.start_ns <= merged[-1].end_ns:
                previous = merged[-1]
                merged[-1] = Window(previous.start_ns, max(previous.end_ns, item.end_ns))
            else:
                merged.append(item)
        if len(merged) > self.capacity or not reserve(tuple(merged)):
            raise ValueError('Trigger retention admission exhausted')
        self.windows = tuple(merged)
        missing_pre_ns = max(0, min(timestamp_ns, retained_since_ns) - proposed.start_ns)
        return proposed, missing_pre_ns
