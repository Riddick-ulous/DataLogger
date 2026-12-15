"""Bounded live source for the shared SysInspect observation interface."""

from collections import deque
from fractions import Fraction

from engineering.network.client import Client
from engineering.sysinspect.offline import Channel
from engineering.sysinspect.relay import Relay
from engineering.ui.desktop_services import DesktopServices
from engineering.ui.time_window import Point, finite


class LiveRecording:
    def __init__(self, address, key, objects, *, expected=None, **config):
        with Client(address) as client:
            device = client.hello(expected if expected is not None else client.call('identify'), key)
            catalog = {row['object_id']: row for row in client.call('catalog')}
        self.name = f"Live · {device['identity']}"
        self.parts = {Channel(catalog[identity]['name'], 0, index): identity
                      for index, identity in enumerate(objects)}
        self.rows = {key: deque(maxlen=4096) for key in objects}
        self.context = {}
        self.units = {key: catalog[key]['unit'] for key in objects}
        self.relay = Relay(device, key, objects, **config)

    def poll(self):
        for identity, batch in self.relay.pump().items():
            for index, row in enumerate(batch['samples']):
                context = tuple(row[key] for key in ('boot', 'generation', 'epoch', 'domain', 'node', 'core', 'task'))
                if self.context.get(identity) != context:
                    self.context[identity] = context
                    self.rows[identity].clear()
                value, _ = DesktopServices.decode_sample(row)
                self.rows[identity].append(Point(
                    Fraction(row['source_ns'], 10**9),
                    value if row['quality'] & 1 and finite(value) else None,
                    row['commit'], bool(index == 0 and batch['dropped']), row['quality']))

    def clock(self, channel):
        context = self.context.get(self.parts[channel])
        return context[:4] if context is not None else None

    def observations(self, channel, window):
        key = self.parts[channel]
        for point in self.rows[key]:
            if window.lower <= point.stamp <= window.upper:
                yield point, self.units[key]

    def close(self):
        self.relay.close()
