import unittest

from services.measurement.acquisition import AcquisitionManager


class Acquisition(unittest.TestCase):
    def test_overlap_loss_rate_lease_and_generation(self):
        src = ("signal", 1)
        manager = AcquisitionManager(("boot", 3), [src], lambda principal, *_: principal != "deny")
        with self.assertRaises(PermissionError):
            manager.open("deny", expires_ns=20, now_ns=0)
        fast, slow, sparse = [manager.open(name, expires_ns=20, now_ns=0)
                              for name in ("fast", "slow", "sparse")]
        manager.subscribe(fast, src, interval_ns=0, depth=4)
        manager.subscribe(slow, src, interval_ns=0, depth=1)
        manager.subscribe(sparse, src, interval_ns=2, depth=4)
        for index in range(3):
            self.assertTrue(manager.publish(("boot", 3), src, index, 100 + index, now_ns=index))
        self.assertEqual(manager.observed[src], 3)
        self.assertEqual(manager.drain(fast, src, now_ns=3), (((0, 100), (1, 101), (2, 102)), 0))
        self.assertEqual(manager.drain(slow, src, now_ns=3), (((0, 100),), 2))
        self.assertEqual(manager.drain(sparse, src, now_ns=3), (((0, 100), (2, 102)), 0))
        with self.assertRaises(KeyError):
            manager.drain(fast, src, now_ns=20)
        manager.retire(("new", 4))
        self.assertFalse(manager.publish(("boot", 3), src, 21, 100, now_ns=21))
