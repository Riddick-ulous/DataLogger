import unittest

from services.measurement.acquisition import AcquisitionManager


class Acquisition(unittest.TestCase):
    def test_unsubscribe_rolls_back_only_the_rejected_route(self):
        first, second = ('signal', 1), ('signal', 2)
        manager = AcquisitionManager(('boot', 1), [first, second], lambda *_: True,
                                     max_slots=4, max_queue_cells=8)
        token = manager.open('operator', expires_ns=100, now_ns=0)
        manager.subscribe_many(token, ((first, 0, 2), (second, 5, 3)))
        self.assertTrue(manager.unsubscribe(token, first))
        self.assertFalse(manager.unsubscribe(token, first))
        self.assertEqual(manager.used_slots, 1)
        self.assertEqual(manager.used_queue_cells, 3)
        self.assertTrue(manager.publish(('boot', 1), second, 11, 'kept', now_ns=11))
        self.assertEqual(manager.drain(token, second, now_ns=11), (((11, 'kept'),), 0))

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
        manager.renew(fast, expires_ns=25, now_ns=19)
        self.assertEqual(manager.drain(fast, src, now_ns=20), ((), 0))
        with self.assertRaises(KeyError):
            manager.drain(slow, src, now_ns=20)
        with self.assertRaises(KeyError):
            manager.renew(fast, expires_ns=26, now_ns=25)
        manager.retire(("new", 4))
        self.assertFalse(manager.publish(("boot", 3), src, 21, 100, now_ns=21))

    def test_sixteen_sessions_do_not_duplicate_source_or_mutate_recording(self):
        src = ("D4", 1)
        manager = AcquisitionManager((1, 3), [src], lambda *_: True)
        recorder = manager.open("recorder", expires_ns=100, now_ns=0)
        manager.subscribe(recorder, src, interval_ns=0, depth=2)
        clients = [manager.open(str(i), expires_ns=100, now_ns=0) for i in range(15)]
        for client in clients:
            manager.subscribe(client, src, interval_ns=5, depth=1)
        with self.assertRaises(ValueError):
            manager.open("over-capacity", expires_ns=100, now_ns=0)
        for time in (0, 1, 2):
            self.assertTrue(manager.publish((1, 3), src, time, time, now_ns=time))
        self.assertEqual(manager.observed[src], 3)
        self.assertEqual(manager.drain(recorder, src, now_ns=2), (((0, 0), (1, 1)), 1))
        for client in clients:
            self.assertEqual(manager.drain(client, src, now_ns=2), (((0, 0),), 0))
            manager.close(client)
        self.assertTrue(manager.publish((1, 3), src, 3, 3, now_ns=3))
        self.assertEqual(manager.drain(recorder, src, now_ns=3), (((3, 3),), 0))

    def test_telemetry_reserves_all_cells_or_none_and_releases_on_expiry(self):
        from services.telemetry.profiles import Profiles

        sources = {'speed': 1, 'state': 2}
        manager = AcquisitionManager(('boot', 3), sources.values(), lambda *_: True, max_queue_cells=32)
        measurement = manager.open('display', expires_ns=10, now_ns=0)
        telemetry = manager.open('relay', expires_ns=20, now_ns=0)
        manager.subscribe(measurement, 1, interval_ns=0, depth=1)
        profiles = Profiles(manager, sources)
        with self.assertRaisesRegex(ValueError, 'queue capacity'):
            profiles.attach(telemetry, ['speed', 'state'], 0)
        self.assertEqual((manager.used_slots, manager.used_queue_cells), (1, 1))
        self.assertEqual(manager.sessions[telemetry][2], {})
        manager.expire(10)
        profiles.attach(telemetry, ['speed', 'state'], 0)
        self.assertEqual((manager.used_slots, manager.used_queue_cells), (2, 32))
        manager.close(telemetry)
        self.assertEqual((manager.used_slots, manager.used_queue_cells), (0, 0))
