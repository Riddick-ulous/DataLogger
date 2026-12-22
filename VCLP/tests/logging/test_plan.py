import unittest
from uuid import UUID

from core.catalog.catalog import Catalog
from engineering.sysadmin.application_profile import logging_limits
from services.logging.plan import (
    AUTHORED_USER_DEPTH, LoggingTable, SCALAR_PAYLOAD_BYTES, SECOND_NS,
    authored_queue_payload, authored_window_rows,
)
from services.logging.trigger import TriggerWindows, Window


class LoggingTest(unittest.TestCase):
    def test_authored_capture_reserves_the_approved_capacity_profiles(self):
        for count, rate, window in ((32768, 32768, 32768), (1024, 2048000, 40960)):
            with self.subTest(count=count, rate=rate):
                limits = logging_limits({'log_channel_limit': count, 'log_rate_limit': rate})
                self.assertEqual(limits, {'channel_limit': count, 'rate_limit': rate})
                self.assertEqual(authored_window_rows(count, rate), window)
                self.assertEqual(authored_queue_payload(count, rate),
                                 AUTHORED_USER_DEPTH * SCALAR_PAYLOAD_BYTES * window)
        for key, budget in (('log_channel_limit', 32769), ('log_rate_limit', 2048001)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, 'authored Host envelope'):
                logging_limits({key: budget})

    def test_storage_rate_and_mandatory_profile_are_independent(self):
        signal = str(UUID(int=1))
        catalog = Catalog([{'object_id': signal, 'name': 'App.Speed', 'source_key': 'test:speed',
                            'owner': 'test', 'kind': 'signal', 'capabilities': ['loggable'],
                            'unit': '1', 'dimension': 'dimensionless', 'type': {'kind': 'u64'}}],
                          {'1': 'dimensionless'}, 1)
        empty = dict(schema=1, generation=1, selections=[])
        full = dict(empty, selections=[{'object_id': signal, 'mode': 'periodic', 'interval_ns': 10_000_000}])
        self.assertEqual(len(LoggingTable.compile(empty, catalog).mandatory_ids), 76)
        plan = LoggingTable.compile(full, catalog, rate_limit=100)
        self.assertEqual(plan.reserved_user_rate, 100)
        self.assertEqual(plan.selections[0].due(10_000_000, 35_000_000), (30_000_000, 2, 40_000_000))
        self.assertEqual(plan.selections[0].due(10_000_000, 9_000_000), (None, 0, 10_000_000))
        with self.assertRaisesRegex(ValueError, 'storage rate'):
            LoggingTable.compile(full, catalog, rate_limit=99)

    def test_retrigger_union_and_reserve_failure_keep_existing_windows(self):
        policy = TriggerWindows(capacity=1)
        second = SECOND_NS
        proposed, missing = policy.trigger(100*second, 50*second, lambda _: True)
        self.assertEqual((proposed, missing), (Window(40*second, 160*second), 10*second))
        policy.trigger(150*second, 50*second, lambda _: True)
        prior = (Window(40*second, 210*second),)
        self.assertEqual(policy.windows, prior)
        for t in (180, 400):
            with self.assertRaisesRegex(ValueError, 'admission exhausted'):
                policy.trigger(t*second, 50*second, lambda _: False)
            self.assertEqual(policy.windows, prior)
        policy.expire(210*second)
        self.assertEqual(policy.windows, ())

    def test_level_debounce_holdoff_and_invalid_reset(self):
        from types import SimpleNamespace
        from services.logging.rules import Rule

        high = SimpleNamespace(quality=1, bits=1)
        invalid = SimpleNamespace(quality=0, bits=1)
        rule = Rule('level', 1, 'level', 100, 300)
        self.assertIsNone(rule.observe(high, 0))
        self.assertIsNone(rule.observe(invalid, 100))
        self.assertIsNone(rule.observe(high, 150))
        first = rule.observe(high, 250)
        self.assertEqual(first.event, 'level-1')
        self.assertIsNone(rule.observe(high, 549))
        second = rule.observe(high, 550)
        self.assertEqual(second.event, first.event)

    def test_typed_delta_and_quality_at_full_uint64_precision(self):
        from types import SimpleNamespace
        from services.logging.capture import Source
        from services.logging.plan import Sampling

        def row(value, quality=1):
            return SimpleNamespace(bits=value, quality=quality, type=7)

        base = 2**64 - 17
        source = Source(Sampling('signal', 'delta', 10, 4, 2), 0, emitted=row(base))
        self.assertFalse(source.wants_event(row(base + 3)))
        self.assertTrue(source.wants_event(row(base + 4)))
        self.assertTrue(source.wants_event(row(base + 3)))
        self.assertFalse(source.wants_event(row(base + 2)))
        self.assertTrue(source.wants_event(row(base + 2, quality=0)))
        source.emitted = row(base + 2, quality=0)
        self.assertFalse(source.wants_event(row(base + 6, quality=0)))
        self.assertTrue(source.wants_event(row(base + 2)))
