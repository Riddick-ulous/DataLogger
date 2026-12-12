"""Engineering view of a coherent group acknowledged by the native mirror."""
from dataclasses import dataclass


@dataclass(frozen=True)
class PeerGroup:
    valid: bool
    boot: str | None = None
    node: int | None = None
    generation: int | None = None
    epoch: int | None = None
    sequence: int | None = None
    mirror_commit: int | None = None
    # Slot, original quality, scalar type, exact source nanoseconds, bits.
    values: tuple = ()


class PeerMeasurements:
    def __init__(self, acquisition, source, incarnation):
        self.acquisition, self.source, self.incarnation = acquisition, source, incarnation
        self.current = None

    def acknowledge(self, bridge, command, status, now_ns):
        action = command.partition(" ")[0]
        if status != "peer 0" or action == "5":
            if self.current is not None and not self.current.valid and not self.current.values:
                return
            group = PeerGroup(False)
            boundary = True
        elif action == "4":
            header, records = bridge.current
            baseline = command.split(maxsplit=3)[2] == "1"
            boot = command.split(maxsplit=4)[3]
            values = tuple((slot, quality, scalar, header.base_time_ns + offset, bits)
                           for slot, quality, scalar, offset, bits in sorted(records))
            group = PeerGroup(all(item[1] & 1 for item in values), boot, header.source,
                              header.generation, header.epoch, header.sequence, bridge.commit, values)
            boundary = (baseline or self.current is None or group.valid != self.current.valid
                        or (group.boot, group.generation, group.epoch) !=
                        (self.current.boot, self.current.generation, self.current.epoch))
        else:
            return

        if boundary:
            self.acquisition.invalidate_source(self.source)
        source_ns = min((item[3] for item in group.values), default=None)
        if self.acquisition.publish(self.incarnation, self.source, source_ns, group, now_ns=now_ns):
            self.current = group
