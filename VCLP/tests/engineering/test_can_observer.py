import unittest

from engineering.network.can_observer import CanObserver
from services.capture.raw import RawFrame


class CanObserverTest(unittest.TestCase):
    def test_overwrite_count_and_filters_are_reader_independent(self):
        tap = CanObserver()
        for sequence in range(300):
            tap.observe(RawFrame('boot', sequence % 2, sequence, 0, sequence, sequence,
                                 1, bytes(8), identifier=0x321), None)
        slow = tap.read(0, bus=1)
        self.assertEqual(slow['overwritten_before_filter'], 44)
        self.assertEqual(len(slow['frames']), 64)
        self.assertEqual(slow['observed_bus_counts'], [150, 150, 0, 0])
        self.assertEqual(tap.read(0, bus=1), slow)
        self.assertEqual(tap.read(slow['cursor'])['overwritten_before_filter'], 0)
