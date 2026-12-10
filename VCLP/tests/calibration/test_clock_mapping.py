from dataclasses import replace
import unittest
from uuid import UUID

from core.time.mapping import AffineMapping, ClockMapping
from core.time.status import TimeStatus


class ClockMappingTest(unittest.TestCase):
    def test_retains_old_epoch_and_refuses_backward_mapping(self):
        old = TimeStatus(UUID(int=1), 0, UUID(int=2), 1, "LOCKED", 100, 0)
        clock = ClockMapping(AffineMapping(old, 0, 1000, 100_000))
        new = replace(old, epoch=1, master=UUID(int=3), term=2, quality="HOLDOVER")
        with self.assertRaisesRegex(ValueError, "backwards"):
            clock.install(AffineMapping(new, 10000, 11000, 0))
        clock.install(AffineMapping(new, 10000, 11001, -100_000))
        self.assertEqual(clock.convert(9999), (10999, old))
        self.assertEqual(clock.convert(10000), (11001, new))
        self.assertEqual(clock.convert(20000), (21000, new))
        with self.assertRaisesRegex(ValueError, "obsolete"):
            clock.install(AffineMapping(old, 20000, 22000, 0))
