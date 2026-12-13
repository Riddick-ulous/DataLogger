import unittest

from core.can.dbc_tx import compile_tx
from core.can.frame import CanFrame
from core.can.gateway import Gateway, Route
from simulation.transports.network import NetworkProfile
from simulation.transports.virtual_can import BusProfile, VirtualCan
from simulation.virtual_ecu.model import VirtualECU


def frame(identifier, **format):
    return CanFrame(identifier, b'\x08' * 8, 8, **format)


class VirtualCanTests(unittest.TestCase):
    def test_dbc_intel_and_motorola_mux_golden_vectors(self):
        from pathlib import Path
        dbc = Path('tests/runtime/dbc')
        intel = compile_tx((dbc / 'bus0.dbc').read_text(), 'Intel')
        self.assertEqual(intel.encode({'Multiplex': 2, 'Value': 2}).payload.hex(), '0204000000000000')
        with self.assertRaises(ValueError):
            intel.encode({'Multiplex': 2, 'Value': 2.1})
        with self.assertRaises(ValueError):
            intel.encode({'Multiplex': 1, 'Value': 2})
        limited = compile_tx((dbc / 'bus0.dbc').read_text().replace('[0|1025]', '[1|2]'), 'Intel')
        with self.assertRaisesRegex(ValueError, 'declared DBC range'):
            limited.encode({'Multiplex': 2, 'Value': 3})
        source = """BO_ 2147483939 Extended: 12 Node
 SG_ Mux M : 0|4@1+ (1,0) [0|15] "" Node
 SG_ Torque m1 : 15|12@0- (0.25,0) [-512|511] "Nm" Node
"""
        torque = compile_tx(source, 'Extended', fd=True, brs=True)
        encoded = torque.encode({'Mux': 1, 'Torque': -3.5})
        self.assertEqual((encoded.identifier, encoded.extended, encoded.dlc), (0x123, True, 9))
        self.assertEqual(encoded.payload[:3], bytes.fromhex('01ff20'))

    def test_independent_buses_arbitration_queue_miss_and_recovery(self):
        short, extended = frame(0x321), frame((0x321 << 18) + 1, extended=True)
        fd = frame(0x123, fd=True, brs=True)
        ports = {(0, item.identifier, item.extended): 'restbus' for item in (short, extended)}
        ports[1, fd.identifier, False] = 'gateway'
        bus = VirtualCan(42, (BusProfile(1_000_000, 4_000_000, 2),
                              BusProfile(1_000_000, 4_000_000, 1, corruption_ppm=1_000_000)), ports)
        with self.assertRaises(PermissionError):
            bus.submit(0, 'gateway', short, 0, 200_000)
        deadline = bus.buses[0].profile.duration(extended)
        self.assertEqual(bus.submit(0, 'restbus', extended, 0, deadline).state, 'QUEUED')
        self.assertEqual(bus.submit(0, 'restbus', short, 0, 300_000).state, 'QUEUED')
        self.assertEqual(bus.submit(0, 'restbus', short, 0, 300_000).state, 'DROPPED')
        bus.submit(1, 'gateway', fd, 0, 300_000)
        events = list(bus.advance(300_000))
        self.assertEqual([(event.bus, event.state, event.rx) for event in events],
                         [(1, 'SENT', 'RX_CORRUPTED'), (0, 'SENT', 'RX_DELIVERED'), (0, 'EXPIRED', None)])
        bus.cyclic(0, 'restbus', short, first_ns=400_000, interval_ns=200_000, budget_ns=150_000)
        bus.schedule_bus_state(0, 450_000, off=True)
        bus.schedule_bus_state(0, 750_000, off=False)
        self.assertEqual([event.state for event in bus.advance(950_000)],
                         ['QUEUED', 'BUS_OFF_ENTER', 'BUS_OFF', 'BUS_OFF', 'RECOVERED', 'QUEUED', 'SENT'])
        self.assertEqual(bus.diagnostics()[0]['high_water'], 2)

    def test_delayed_can_loss_keeps_successful_tx_distinct_from_rx(self):
        message = frame(3)
        profile = BusProfile(1_000_000, 4_000_000, 1, loss_ppm=1_000_000, delay_ns=100)
        engine = VirtualCan(0, [profile], {(0, 3, False): 'restbus'})
        queued = engine.submit(0, 'restbus', message, 500, 300_000)
        self.assertEqual((queued.request.earliest_ns, queued.request.ready_ns), (500, 600))
        sent, = engine.advance(300_000)
        self.assertEqual((sent.state, sent.started_ns, sent.rx), ('SENT', 600, 'RX_LOST'))
        self.assertEqual(sent.time_ns, 600 + profile.duration(message))

    def test_gateway_cycle_and_rate_limit(self):
        source, target = frame(1), frame(2)
        bus = VirtualCan(1, [BusProfile(1_000_000, 1_000_000, 2)] * 2,
                         {(0, 1, False): 'restbus', (1, 2, False): 'gateway'})
        route = Route(0, 1, 1, False, 2, 'gateway', 100, 1_000_000)
        reverse = Route(1, 0, 2, False, 1, 'restbus', 100, 1_000_000)
        with self.assertRaisesRegex(ValueError, 'cycle'):
            Gateway(bus, [route, reverse])
        gateway = Gateway(bus, [route])
        event, = gateway.forward(0, source)
        self.assertEqual(event.request.frame, target)
        self.assertEqual(list(gateway.forward(0, source)), [])
        self.assertEqual(gateway.rate_limited, 1)

    def test_network_loss_overflow_jitter_and_partition(self):
        def simulate():
            ecu = VirtualECU(42)
            ecu.boot()
            ecu.configure_network(0, 1, NetworkProfile(2, jitter_ns=500))
            ecu.configure_network(1, 2, NetworkProfile(2, loss_ppm=1_000_000))
            ecu.send(0, 1, b'older', 100)
            ecu.send(0, 1, b'newer', 0)
            ecu.send(0, 1, b'overflow', 0)
            ecu.send(1, 2, b'lost', 0)
            ecu.run_until(1000)
            ecu.send(0, 1, b'old link', 500)
            ecu.schedule_fault(1000, 0, 'link_down', peer=1)
            ecu.schedule_send(1000, 0, 1, b'partition', 0)
            ecu.schedule_fault(1001, 0, 'link_up', peer=1)
            ecu.schedule_send(1001, 0, 1, b'rejoined', 0)
            ecu.run_until(2000)
            return ecu.trace[3:]
        trace = simulate()
        self.assertEqual(trace, simulate())
        self.assertEqual([item['reason'] for item in trace if item['kind'] == 'network_drop'],
                         ['overflow', 'injected_loss', 'partition'])
        self.assertEqual([bytes.fromhex(item['payload_hex']) for item in trace if item['kind'] == 'packet' and item['outcome'] == 'delivered'],
                         [b'newer', b'older', b'rejoined'])
        self.assertIn('stale_link', [item.get('outcome') for item in trace])

    def test_application_counter_and_configured_crc_after_encoding(self):
        from core.can.protection import Protection

        recipe = Protection(0, 4, 9, tuple(range(9)), 0x1d, 0xff, 0xff)
        original = CanFrame(1, b'023456789' + bytes(3), 9, fd=True)
        sealed = recipe.apply(original, 17)
        self.assertEqual(sealed.payload[:10], b'123456789\x4b')  # CRC-8/SAE-J1850 check vector.
        self.assertEqual(original.payload[:2], b'02')
        self.assertEqual(recipe.apply(original, 1), sealed)
