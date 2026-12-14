"""In-process IPv4 multicast relay for the experimental loopback ECU adapter."""

from ipaddress import IPv4Address
import json
import socket

from engineering.network.client import Client


_MAX_PACKET = 1200


def _address(group, port):
    ip = IPv4Address(group)
    if ip.packed[0] != 239 or type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError('Expected an administratively scoped IPv4 group and nonprivileged UDP port')
    return str(ip), port


class Relay:
    def __init__(self, device, key, objects, *, group, port, interface, interval_ns=0, client_factory=Client):
        self.destination = _address(group, port)
        self.client = client_factory(device['endpoint'])
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sequence = self.bytes_sent = self.samples_sent = 0
        try:
            self.socket.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, IPv4Address(interface).packed)
            self.socket.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
            self.client.hello(device, key)
            profile = self.client.call('telemetry-attach', objects=objects, interval_ns=interval_ns)
            self.descriptor = {key: device[key] for key in ('identity', 'boot', 'generation', 'catalog_hash')}
            self.descriptor.update(profile, version=1)
        except Exception:
            self.close()
            raise

    def pump(self):
        batch = self.client.call('telemetry-poll')
        if batch['stream'] != self.descriptor['stream']:
            raise ValueError('Retired telemetry stream')
        for identity, data in batch['observations'].items():
            if data['dropped']:
                self.send(identity, None, data['dropped'])
            for row in data['samples']:
                self.send(identity, row, 0)
                self.samples_sent += 1
        return batch['observations']

    def send(self, identity, row, lost):
        message = json.dumps([1, self.descriptor['stream'], self.sequence, identity, row, lost],
                             separators=(',', ':')).encode()
        if len(message) > _MAX_PACKET:
            raise ValueError('Telemetry record exceeds the datagram budget')
        self.bytes_sent += self.socket.sendto(message, self.destination)
        self.sequence += 1

    def close(self):
        self.socket.close()
        self.client.__exit__()


class Receiver:
    def __init__(self, descriptor, *, group, port, interface):
        self.descriptor = descriptor
        address = _address(group, port)
        self.next_sequence = None
        self.gaps = self.reordered = self.source_loss = 0
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.socket.bind(('', port))
            self.socket.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                                   IPv4Address(address[0]).packed + IPv4Address(interface).packed)
        except Exception:
            self.close()
            raise

    def receive(self, timeout=1):
        self.socket.settimeout(timeout)
        for _ in range(64):
            raw = self.socket.recv(_MAX_PACKET + 1)
            if len(raw) > _MAX_PACKET:
                continue
            try:
                version, stream, sequence, identity, row, lost = json.loads(raw)
            except (ValueError, TypeError):
                continue
            if (version != 1 or stream != self.descriptor['stream'] or identity not in self.descriptor['objects']
                    or type(sequence) is not int or sequence < 0 or type(lost) is not int or lost < 0):
                continue
            if row is not None and (not isinstance(row, dict) or row.get('generation') != self.descriptor['generation']
                                    or row.get('boot') != self.descriptor['boot'].replace('-', '')):
                continue
            if self.next_sequence is not None:
                if sequence < self.next_sequence:
                    self.reordered += 1
                    continue
                self.gaps += sequence - self.next_sequence
            self.next_sequence = sequence + 1
            self.source_loss += lost
            return identity, row
        raise ValueError('No admitted telemetry packet within receive budget')

    def close(self):
        self.socket.close()
