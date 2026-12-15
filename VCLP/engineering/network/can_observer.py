"""Bounded observation of admitted SIL frames, independent of Capture."""
from collections import deque


class CanObserver:
    def __init__(self):
        # Port the legacy bounded event-tap behavior (MCU_Sim 0d14dcf,
        # SoftwareV2/sysadmin/scripts/can_monitor.py) without its device transport.
        self.frames = deque(maxlen=256)
        self.counts = [0] * 4
        self.sequence = 0

    def observe(self, frame, esi):
        self.sequence += 1
        self.counts[frame.bus] += 1
        self.frames.append((self.sequence, frame, esi))

    def read(self, after, bus=None, identifier=None):
        if (type(after) is not int or not 0 <= after <= self.sequence
                or bus is not None and (type(bus) is not int or not 0 <= bus < 4)
                or identifier is not None and (type(identifier) is not int or not 0 <= identifier <= 0x1fffffff)):
            raise ValueError('Invalid CAN observation cursor or filter')
        oldest = self.frames[0][0] if self.frames else self.sequence + 1
        dropped = max(0, oldest - 1 - after)
        rows = []
        cursor = max(after, oldest - 1)
        for sequence, frame, esi in self.frames:
            if sequence <= cursor:
                continue
            cursor = sequence
            if ((bus is not None and frame.bus != bus)
                    or (identifier is not None and frame.identifier != identifier)):
                continue
            rows.append({'bus': frame.bus, 'identifier': frame.identifier,
                         'direction': 'TX' if frame.tx else 'RX', 'dlc': frame.dlc,
                         'length': len(frame.payload), 'payload': frame.payload.hex(),
                         'fd': frame.fd, 'brs': frame.brs, 'esi': esi, 'ide': frame.extended,
                         'source_ns': frame.source_ns, 'rx_ns': frame.rx_ns})
            if len(rows) == 64:
                break
        return {'cursor': cursor, 'frames': rows, 'overwritten_before_filter': dropped,
                'observed_bus_counts': self.counts.copy(), 'bus_load': None}
