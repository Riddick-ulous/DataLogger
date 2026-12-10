from dataclasses import replace
import unittest
from uuid import UUID

from core.time.status import TimeStatus
from services.calibration.scheduled import PrepareReceipt, validate_pre_arm


class ScheduledPreparation(unittest.TestCase):
    def test_pre_arm_rechecks_time_and_participant_generation(self):
        clock = TimeStatus(UUID(int=1), 2, UUID(int=3), 4, "LOCKED", 5, 95)
        tx, a, b = (UUID(int=value) for value in (10, 11, 12))
        receipts = [PrepareReceipt(node, boot, tx, "base", "target", clock, True)
                    for node, boot in (("A", a), ("B", b))]
        inputs = dict(transaction=tx, base="base", target="target", participants={"A": a, "B": b},
                      receipts=receipts, clock=clock, prepared_clock=clock, now_ns=100,
                      apply_ns=200, deadline_ns=150, min_lead_ns=20, max_uncertainty_ns=10,
                      max_sync_age_ns=10, boundary_admitted=lambda node, time: time == 200)
        validate_pre_arm(**inputs)
        cases = [
            (dict(receipts=receipts[:1]), "participant unavailable"),
            (dict(receipts=[receipts[0], replace(receipts[1], target="other")]), "incompatible"),
            (dict(participants={"A": a, "B": UUID(int=13)}), "incompatible"),
            (dict(clock=replace(clock, term=5)), "generation changed"),
            (dict(clock=replace(clock, quality="PARTITIONED")), "time quality"),
            (dict(clock=replace(clock, uncertainty_ns=11)), "time quality"),
            (dict(deadline_ns=100), "deadline"),
            (dict(boundary_admitted=lambda *_: False), "task boundary"),
        ]
        for change, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                validate_pre_arm(**(inputs | change))
