"""Loopback multicast for the actual reference acquisition profiles."""
from contextlib import closing
from dataclasses import asdict
import json
import socket

from engineering.network.host import LEASE_NS, json_value
from engineering.sysinspect.relay import Receiver, Relay
from services.telemetry.profiles import Profiles


def observation_json(value):
    return json.loads(json.dumps(asdict(value), default=json_value))


class LocalRelayClient:
    """Provide the existing in-process Engineering services to the relay."""
    def __init__(self, acquisition, profiles, now):
        self.acquisition, self.profiles, self.now = acquisition, profiles, now
        self.token = None

    def hello(self, device, _):
        now = self.now()
        self.token = self.acquisition.open('reader', expires_ns=now + LEASE_NS, now_ns=now)

    def call(self, cmd, **fields):
        if cmd == 'telemetry-attach':
            return self.profiles.attach(self.token, fields['objects'], fields['interval_ns'])
        if cmd == 'telemetry-poll':
            now = self.now()
            self.acquisition.renew(self.token, expires_ns=now + LEASE_NS, now_ns=now)
            batch = self.profiles.poll(self.token, now)
            for data in batch['observations'].values():
                data['samples'] = [observation_json(row) for row in data['samples']]
            return batch
        raise ValueError('Unsupported reference telemetry operation')

    def __exit__(self, *_):
        if self.token in self.acquisition.sessions:
            self.acquisition.close(self.token)


def start_relays(stack, acquisition, sources, plans, boots, catalog_hash, now):
    profiles = Profiles(acquisition, sources)
    streams = []
    for node in range(2):
        objects = [plan['outputs'][0] for plan in plans if plan['node'] == node + 1]
        with closing(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        settings = {'group': f'239.42.10.{20 + node}', 'port': port, 'interface': '127.0.0.1'}
        device = {'endpoint': None, 'identity': f'reference-node-{node+1}', 'boot': boots[node],
                  'generation': 1, 'catalog_hash': catalog_hash}
        relay = stack.enter_context(closing(Relay(device, None, objects, **settings,
            client_factory=lambda _: LocalRelayClient(acquisition, profiles, now))))
        receiver = stack.enter_context(closing(Receiver(relay.descriptor, **settings)))
        streams.append((relay, receiver))
    return streams


def pump_relays(streams):
    result = {}
    for relay, receiver in streams:
        batch = relay.pump()
        expected = [(identity, row) for identity, data in batch.items() for row in data['samples']]
        if any(data['dropped'] for data in batch.values()):
            raise RuntimeError('Reference telemetry queue dropped admitted observations')
        delivered = [receiver.receive() for _ in expected]
        if delivered != expected or receiver.gaps or receiver.source_loss:
            raise RuntimeError('Reference multicast relay lost committed observations')
        result.update(batch)
    return result
