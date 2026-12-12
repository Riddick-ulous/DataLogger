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


class CoordinatedClockTest(unittest.TestCase):
    def test_partition_failover_holdover_and_rejoin(self):
        from core.time.coordination import HostTimeCoordinator

        a, b = UUID(int=2), UUID(int=3)
        initial = TimeStatus(UUID(int=1), 0, a, 1, "LOCKED", 100, 0)
        clock = ClockMapping(AffineMapping(initial, 0, 1000, 0))
        owner = HostTimeCoordinator(clock, drift_bound_ppb=1_000_000)
        self.assertEqual(owner.observe(9)[0], 1009)
        owner.master_lost(10, standby=b)
        timestamp, partitioned = owner.observe(1010)
        self.assertEqual(timestamp, 2010)
        self.assertEqual((partitioned.quality, partitioned.master, partitioned.uncertainty_ns),
                         ("PARTITIONED", a, 101))
        owner.master_lost(1011, standby=b, alternate_domain_confirmed=True)
        timestamp, held = owner.observe(2011)
        self.assertEqual(timestamp, 3011)
        self.assertEqual((held.quality, held.master, held.term, held.epoch, held.uncertainty_ns),
                         ("HOLDOVER", b, 2, 1, 103))
        with self.assertRaisesRegex(ValueError, "backwards"):
            owner.observe(2010)
        restored = replace(held, quality="LOCKED", last_sync_ns=2012, uncertainty_ns=110)
        with self.assertRaisesRegex(ValueError, "current master"):
            owner.rejoin(AffineMapping(replace(restored, master=a), 2012, 3012, 0))
        with self.assertRaisesRegex(ValueError, "current master"):
            owner.rejoin(AffineMapping(initial, 2012, 3012, 0))
        owner.rejoin(AffineMapping(restored, 2012, 3012, 0))
        self.assertEqual(owner.observe(2013), (3013, restored))
        self.assertEqual(clock.convert(9), (1009, initial))
