"""Independent stream completion and conservative common retention frontier."""
import unittest

from services.storage.retention import Retention, RetentionProfile, RetentionRequest


SECOND_NS = 1_000_000_000


class RetentionStreamFrontierTest(unittest.TestCase):
    def setUp(self):
        self.owner = Retention(RetentionProfile(500_000, 1_000, 2), 0)
        self.manifest = {'segments': [], 'retention': {'events': {}, 'evicted_segments': 0}}
        for stream in ('user/0', 'system-core', 'raw-can', 'system-events', 'logging-events'):
            self.owner.register_stream(self.manifest, stream)

    def commit(self, stream, sequence, end_seconds):
        entry = {'name': f'{stream}-{sequence}.mf4', 'sequence': sequence, 'size': 100}
        removed = self.owner.commit(self.manifest, entry, end_seconds * SECOND_NS,
                                    end_seconds * SECOND_NS, 100, stream_id=stream)
        self.assertEqual(removed, [])

    def idle(self, stream, through_seconds):
        through_ns = through_seconds * SECOND_NS
        self.owner.advance_stream(
            self.manifest, stream, through_ns, idle=True,
            fence={'stream_id': stream, 'through_ns': through_ns,
                   'producer_sequence': 4, 'persisted_sequence': 4, 'pending_records': 0})

    def test_out_of_order_stream_commits_do_not_advance_common_frontier(self):
        self.commit('user/0', 0, 60)
        self.commit('raw-can', 0, 58)
        self.commit('system-core', 0, 59)
        self.assertEqual(self.owner.latest_ns, 0)
        self.assertEqual(self.manifest['retention']['confirmed_through_ns'], 0)

        self.idle('system-events', 57)
        self.idle('logging-events', 57)
        self.assertEqual(self.owner.latest_ns, 57 * SECOND_NS)
        self.owner.advance_stream(self.manifest, 'user/0', 61 * SECOND_NS)
        self.owner.advance_stream(self.manifest, 'raw-can', 61 * SECOND_NS)
        self.owner.advance_stream(self.manifest, 'system-core', 61 * SECOND_NS)
        self.assertEqual(self.owner.latest_ns, 57 * SECOND_NS)

        # An explicit idle watermark means no event occurred through this
        # timestamp; it does not fabricate an event segment.
        self.idle('system-events', 61)
        self.idle('logging-events', 61)
        self.assertEqual(self.owner.latest_ns, 61 * SECOND_NS)
        self.assertEqual(len(self.manifest['segments']), 3)

    def test_stream_watermark_is_monotonic_and_independent(self):
        self.commit('raw-can', 0, 20)
        with self.assertRaisesRegex(ValueError, 'watermark'):
            self.owner.advance_stream(self.manifest, 'raw-can', 19 * SECOND_NS)
        self.commit('user/0', 0, 20)
        self.commit('system-core', 0, 20)
        self.idle('system-events', 20)
        self.idle('logging-events', 20)
        self.assertEqual(self.owner.latest_ns, 20 * SECOND_NS)

    def test_unknown_stream_cannot_advance_retention(self):
        with self.assertRaisesRegex(ValueError, 'watermark'):
            self.owner.advance_stream(self.manifest, 'unadmitted', SECOND_NS)

    def test_one_stream_cannot_claim_common_pretrigger_history(self):
        for stream in ('user/0', 'system-core', 'raw-can'):
            self.commit(stream, 0, 60)
        self.owner.request(self.manifest, RetentionRequest('trigger', 'unconfirmed', 60 * SECOND_NS))
        event = self.manifest['retention']['events']['unconfirmed']
        self.assertEqual(event['available_from_ns'], 60 * SECOND_NS)

    def test_idle_watermarks_confirm_sparse_stream_history_without_rows(self):
        for stream in ('user/0', 'system-core', 'raw-can'):
            self.commit(stream, 0, 60)
        for stream in ('system-events', 'logging-events'):
            self.idle(stream, 60)
        self.owner.request(self.manifest, RetentionRequest('trigger', 'idle', 60 * SECOND_NS))
        event = self.manifest['retention']['events']['idle']
        self.assertEqual(event['available_from_ns'], 60 * SECOND_NS)
        self.assertEqual(self.manifest['retention']['stream_idle_through'], {
            'system-events': 60 * SECOND_NS, 'logging-events': 60 * SECOND_NS})

    def test_rolling_eviction_waits_for_every_stream_and_preserves_reader_pins(self):
        for stream in ('user/0', 'system-core', 'raw-can'):
            self.commit(stream, 0, 1)
        for stream in ('system-events', 'logging-events'):
            self.idle(stream, 1)
        token = self.owner.admit_reader(self.manifest)
        for stream in ('user/0', 'system-core', 'raw-can'):
            self.commit(stream, 1, 70)
        for stream in ('system-events', 'logging-events'):
            self.idle(stream, 70)
        # A reader pin protects all members of its immutable snapshot while the
        # common frontier advances; releasing it makes old segments evictable.
        self.assertIn('user/0-0.mf4', {item['name'] for item in self.manifest['segments']})
        self.owner.release_reader(token)
        removed = self.owner.trim(self.manifest, self.manifest['segments'], self.owner.latest_ns)
        self.assertIn('user/0-0.mf4', {item['name'] for item in removed})

    def test_idle_watermark_requires_a_complete_persistence_fence(self):
        with self.assertRaisesRegex(ValueError, 'producer/persistence fence'):
            self.owner.advance_stream(
                self.manifest, 'system-events', SECOND_NS, idle=True,
                fence={'stream_id': 'system-events', 'through_ns': SECOND_NS,
                       'producer_sequence': 2, 'persisted_sequence': 1, 'pending_records': 1})
        self.assertEqual(self.owner.stream_progress['system-events'], 0)

    def test_multi_second_segment_uses_its_actual_duration_budget(self):
        # A ten-second finalized artifact may legitimately exceed one second
        # of offered bytes. Separate streams in that same bucket still share
        # one aggregate ten-second envelope.
        self.owner.profile = RetentionProfile(500_000, 1_000, 2)
        entry = {'name': 'user-0.mf4', 'sequence': 0, 'size': 9_000}
        self.owner.commit(self.manifest, entry, SECOND_NS, 10 * SECOND_NS, 9_000,
                          stream_id='user/0')
        with self.assertRaisesRegex(ValueError, 'segment burst'):
            self.owner.commit(self.manifest, {'name': 'core-0.mf4', 'sequence': 0},
                              SECOND_NS, 10 * SECOND_NS, 2_000, stream_id='system-core')

    def test_retrigger_merges_window_and_insufficient_reservation_is_rejected(self):
        self.owner.request(self.manifest, RetentionRequest('trigger', 'launch', 60 * SECOND_NS))
        self.owner.request(self.manifest, RetentionRequest('trigger', 'launch', 70 * SECOND_NS))
        event = self.manifest['retention']['events']['launch']
        self.assertEqual((event['start_ns'], event['end_ns']), (0, 130 * SECOND_NS))
        self.assertEqual(event['triggers_ns'], [60 * SECOND_NS, 70 * SECOND_NS])

        small = Retention(RetentionProfile(70_000, 1_000, 2), 0)
        manifest = {'segments': [], 'retention': {'events': {}, 'evicted_segments': 0}}
        small.register_stream(manifest, 'user/0')
        with self.assertRaisesRegex(ValueError, 'retention admission exhausted'):
            small.request(manifest, RetentionRequest('trigger', 'too-large', 60 * SECOND_NS))
        self.assertEqual(manifest['retention']['events'], {})


if __name__ == '__main__':
    unittest.main()
