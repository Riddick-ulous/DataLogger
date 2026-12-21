"""Scheduled logical SIL activation using the existing calibration transaction owner."""
from uuid import UUID

from services.calibration.local import LocalCalibration
from services.calibration.scheduled import PrepareReceipt, validate_pre_arm


class AuthoredCalibration:
    """Control both native inactive banks while the logical dispatcher is quiescent.

    The native runners hold releases at the armed boundary until verified.
    An uncertain comparison never releases a participant to execute a task.
    """

    def __init__(self, catalog, active, participants, *, authorize, journal):
        self.participants = participants
        self.bound = self.incarnations()
        self.stamp = None
        self.prepared_clock = None
        self.activation_clock = None
        self.clock_limits = None
        self.service = LocalCalibration(catalog, active, self, authorize=authorize, journal=journal)

    def incarnations(self):
        if set(self.participants) != {1, 2} or any(
                owner.process.poll() is not None for owner in self.participants.values()):
            raise RuntimeError('Both authored calibration participants must be alive')
        return {node: (owner.process.pid, owner.boot, owner.deployment_generation())
                for node, owner in sorted(self.participants.items())}

    def revision(self):
        if self.incarnations() != self.bound:
            raise RuntimeError('Authored calibration participant incarnation changed')
        revisions = {owner.revision() for owner in self.participants.values()}
        if len(revisions) != 1:
            raise RuntimeError('Authored calibration participants disagree on active revision')
        return revisions.pop()

    def prepare(self, base, target):
        self.revision()
        prepared = []
        try:
            for owner in self.participants.values():
                owner.prepare(base, target)
                prepared.append(owner)
        except (ValueError, RuntimeError):
            for owner in prepared:
                owner.abort()
            raise

    def prepare_transaction(self, tx, now, clock):
        self.service.prepare(tx, now)
        self.prepared_clock = clock

    def arm_transaction(self, tx, *, now, stamp, clock, participant_times, deadline,
                        min_lead, max_uncertainty, max_sync_age):
        if self.service.pending != tx or self.stamp is not None or self.prepared_clock is None:
            raise ValueError('Authored calibration transaction is not ready to arm')
        if self.incarnations() != self.bound:
            raise RuntimeError('Authored calibration participant incarnation changed')
        boots = {node: UUID(hex=item[1]) for node, item in self.bound.items()}
        receipts = [PrepareReceipt(node, boots[node], tx.identity, tx.base, tx.target.identity, state, True)
                    for node, state in participant_times.items()]
        validate_pre_arm(transaction=tx.identity, base=tx.base, target=tx.target.identity,
                         participants=boots, receipts=receipts, clock=clock, prepared_clock=self.prepared_clock,
                         now_ns=now, apply_ns=stamp, deadline_ns=deadline, min_lead_ns=min_lead,
                         max_uncertainty_ns=max_uncertainty, max_sync_age_ns=max_sync_age,
                         boundary_admitted=lambda node, time:
                         self.participants[node].request(f'cal-boundary {time}') == 'cal 0')
        try:
            for owner in self.participants.values():
                owner._calibrate(f'cal-arm {stamp}')
        except (ValueError, RuntimeError):
            self.service.abort(tx, now)
            raise
        self.stamp = stamp
        self.clock_limits = max_uncertainty, max_sync_age

    def activate(self):
        # Called by the existing journalled transaction owner at the
        # exact application boundary. Nodes do not dispatch in this call.
        if self.incarnations() != self.bound or self.stamp is None:
            raise RuntimeError('Authored calibration boundary lost a participant or arm')
        clock, participant_times = self.activation_clock
        max_uncertainty, max_sync_age = self.clock_limits
        if set(participant_times) != self.bound.keys() or any(
                state.generation != self.prepared_clock.generation or state.quality != 'LOCKED'
                or state.uncertainty_ns > max_uncertainty
                or not 0 <= self.stamp - state.last_sync_ns <= max_sync_age
                for state in (clock, *participant_times.values())):
            raise RuntimeError('Authored calibration activation lost clock admission')
        for owner in self.participants.values():
            owner._calibrate(f'cal-apply {self.stamp}')

    def activate_transaction(self, tx, now, clock, participant_times):
        if now != self.stamp:
            raise ValueError('Not the armed authored calibration boundary')
        self.activation_clock = clock, participant_times
        self.service.activate_at_boundary(tx, now)
        self.resume(tx.target.identity)

    def reconcile(self, tx, now):
        self.service.reconcile(tx, now)
        if self.service.transactions[tx.identity][1] == 'APPLIED':
            self.resume(tx.target.identity)

    def resume(self, revision):
        if self.revision() != revision:
            raise RuntimeError('Authored calibration revision is not yet verified')
        for owner in self.participants.values():
            owner._calibrate(f'cal-resume {revision}')
        self.stamp = None
        self.prepared_clock = None

    def abort(self):
        if self.incarnations() != self.bound:
            raise RuntimeError('Cannot abort an unknown authored calibration participant')
        for owner in self.participants.values():
            owner.abort()
        self.stamp = None
        self.prepared_clock = None
