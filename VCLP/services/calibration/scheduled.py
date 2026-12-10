"""Pure pre-arm admission for a scheduled calibration apply.

Admission does not arm a runtime. This check is repeated against fresh time
and readiness evidence before any future coordinator may arm participants.
"""
from dataclasses import dataclass
from uuid import UUID

from core.time.status import TimeStatus


@dataclass(frozen=True)
class PrepareReceipt:
    participant: str
    boot: UUID
    transaction: UUID
    base: str
    target: str
    time: TimeStatus
    ready: bool


def validate_pre_arm(*, transaction, base, target, participants, receipts, clock,
                     prepared_clock, now_ns, apply_ns, deadline_ns, min_lead_ns,
                     max_uncertainty_ns, max_sync_age_ns, boundary_admitted):
    intervals = (now_ns, apply_ns, deadline_ns, min_lead_ns,
                 max_uncertainty_ns, max_sync_age_ns)
    if any(type(value) is not int or value < 0 for value in intervals):
        raise ValueError("invalid scheduled apply bounds")
    if min_lead_ns == 0 or now_ns >= deadline_ns or apply_ns - now_ns < min_lead_ns:
        raise ValueError("scheduled apply deadline or lead time unavailable")
    if clock.generation != prepared_clock.generation:
        raise ValueError("clock generation changed after prepare")
    if not participants:
        raise ValueError("scheduled apply needs admitted participants")
    by_node = {}
    for receipt in receipts:
        if receipt.participant not in participants or receipt.participant in by_node:
            raise ValueError("unexpected or duplicate prepare participant")
        by_node[receipt.participant] = receipt
    if by_node.keys() != participants.keys():
        raise ValueError("prepare participant unavailable")
    for time in (clock, *(receipt.time for receipt in by_node.values())):
        if (time.generation != clock.generation or time.quality != "LOCKED"
                or time.uncertainty_ns > max_uncertainty_ns
                or not 0 <= now_ns - time.last_sync_ns <= max_sync_age_ns):
            raise ValueError("scheduled apply time quality unavailable")
    for node, receipt in by_node.items():
        if (receipt.ready is not True or receipt.boot != participants[node]
                or (receipt.transaction, receipt.base, receipt.target) != (transaction, base, target)):
            raise ValueError("stale or incompatible prepare receipt")
        if not boundary_admitted(node, apply_ns):
            raise ValueError("requested activation is not a task boundary")
