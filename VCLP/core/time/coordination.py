"""ICD-06 host clock transitions driven by admitted evidence."""

from dataclasses import replace
from uuid import UUID

from core.time.mapping import AffineMapping


class HostTimeCoordinator:
    def __init__(self, clock, *, drift_bound_ppb):
        if type(drift_bound_ppb) is not int or drift_bound_ppb <= 0:
            raise ValueError("holdover requires an admitted positive drift bound")
        self.clock = clock
        self.drift_bound_ppb = drift_bound_ppb
        self.last_tick = clock.segments[-1].local_tick0
        initial = clock.segments[-1].status
        self.degraded_since = self.last_tick if initial.quality in {"HOLDOVER", "PARTITIONED"} else None

    def observe(self, tick):
        if type(tick) is not int or tick < self.last_tick:
            raise ValueError("local execution clock moved backwards")
        value, status = self.clock.convert(tick)
        self.last_tick = tick
        if status.quality in {"HOLDOVER", "PARTITIONED"}:
            elapsed = tick - self.degraded_since
            increase = (elapsed * self.drift_bound_ppb + 999_999_999) // 1_000_000_000
            status = replace(status, uncertainty_ns=status.uncertainty_ns + increase)
        return value, status

    def master_lost(self, tick, *, standby=None, alternate_domain_confirmed=False):
        if tick <= self.last_tick:
            raise ValueError("loss transition must be at a future tick")
        current = self.clock.segments[-1]
        previous = current.status
        uncertainty = previous.uncertainty_ns
        if self.degraded_since is not None:
            elapsed = tick - self.degraded_since
            uncertainty += (elapsed * self.drift_bound_ppb + 999_999_999) // 1_000_000_000
        if alternate_domain_confirmed:
            if not isinstance(standby, UUID) or standby == previous.master:
                raise ValueError("failover requires a distinct admitted standby boot")
            status = replace(previous, quality="HOLDOVER", master=standby,
                             term=previous.term + 1, epoch=previous.epoch + 1, uncertainty_ns=uncertainty)
        else:
            status = replace(previous, quality="PARTITIONED", uncertainty_ns=uncertainty)
        self.clock.install(AffineMapping(status, tick, current.domain_ns(tick), current.rate_ppb))
        self.degraded_since = tick
        self.last_tick = tick

    def rejoin(self, mapping):
        """Install corroborated lock evidence under the current master.

        Returning preferred nodes remain clients. A different master needs
        a separate, corroborated failover decision.
        """
        current = self.clock.segments[-1].status
        if (mapping.status.master != current.master or mapping.status.term != current.term
                or mapping.status.quality != "LOCKED" or mapping.local_tick0 <= self.last_tick
                or mapping.status.last_sync_ns <= current.last_sync_ns):
            raise ValueError("rejoin lacks fresh evidence from the current master")
        self.clock.install(mapping)
        self.last_tick = mapping.local_tick0
        self.degraded_since = None
