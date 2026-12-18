"""Synthetic timing vectors only; no GNSS/IMU/video format or driver authority."""
import unittest
from uuid import UUID
from core.time.mapping import AffineMapping, ClockMapping
from core.time.status import TimeStatus

ANCHOR = 2**53 + 123
DOMAIN = UUID(int=1)
MASTER = UUID(int=2)


def mapping():
    locked = TimeStatus(DOMAIN, 1, MASTER, 1, 'LOCKED', 100, 0)
    holdover = TimeStatus(DOMAIN, 1, MASTER, 1, 'HOLDOVER', 10000, 50_000_000)
    successor = TimeStatus(DOMAIN, 2, UUID(int=3), 2, 'ACQUIRING', 25000, 100_000_000)
    clock = ClockMapping(AffineMapping(locked, 0, ANCHOR, 0))
    clock.install(AffineMapping(holdover, 50_000_000, ANCHOR + 50_000_000, 0))
    clock.install(AffineMapping(successor, 100_000_000, ANCHOR + 100_000_000, 0))
    return clock


def gnss_vector(clock):
    # 20 Hz synthetic fix timing; UTC validity is deliberately independent.
    return [(tick, *clock.convert(tick), tick < 50_000_000) for tick in range(0, 150_000_001, 50_000_000)]


def imu_vector(clock):
    # 1 kHz timing only, not a sensor or plant model; one explicit dropped index.
    return [(seq, *clock.convert(seq * 1_000_000)) for seq in range(110) if seq != 75]


def camera_vector(clock):
    # 60 Hz integer nanosecond test schedule, one missing frame. PTS uses a
    # fixture-only 90 kHz timebase, not an imposed container timebase.
    return [(seq, seq * 1500, *clock.convert(seq * 10**9 // 60)) for seq in range(9) if seq != 4]


class MediaTimeFixtures(unittest.TestCase):
    def test_gnss_outage_does_not_stop_relative_clock(self):
        fixes = gnss_vector(mapping())
        self.assertEqual([row[1] for row in fixes], [ANCHOR + row[0] for row in fixes])
        self.assertEqual([row[3] for row in fixes], [True, False, False, False])
        self.assertEqual([row[2].quality for row in fixes], ['LOCKED', 'HOLDOVER', 'ACQUIRING', 'ACQUIRING'])
        self.assertEqual([row[2].epoch for row in fixes], [1, 1, 2, 2])

    def test_imu_exact_nanoseconds_and_gap(self):
        rows = imu_vector(mapping())
        self.assertEqual(len(rows), 109)
        self.assertEqual([(a[0], b[0]) for a, b in zip(rows, rows[1:]) if b[0] != a[0]+1], [(74, 76)])
        self.assertTrue(all(stamp == ANCHOR + seq*1_000_000 for seq, stamp, _ in rows))
        self.assertEqual(rows[75][2].uncertainty_ns, 10000)

    def test_camera_pts_mapping_and_gap(self):
        rows = camera_vector(mapping())
        self.assertEqual([row[0] for row in rows], [0, 1, 2, 3, 5, 6, 7, 8])
        self.assertTrue(all(pts == seq*1500 and stamp == ANCHOR + seq*10**9//60 for seq, pts, stamp, _ in rows))
        self.assertTrue(all(state.domain == DOMAIN for _, _, _, state in rows))
        self.assertEqual(rows[-1][3].epoch, 2)

    def test_new_domain_not_silently_combined(self):
        clock = mapping()
        other = TimeStatus(UUID(int=4), 1, MASTER, 1, 'PARTITIONED', 50000, 150_000_000)
        with self.assertRaisesRegex(ValueError, 'separate mapping'):
            clock.install(AffineMapping(other, 150_000_000, ANCHOR+150_000_000, 0))
