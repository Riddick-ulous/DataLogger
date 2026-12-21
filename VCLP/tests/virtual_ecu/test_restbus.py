"""Restbus competes for the same virtual CAN resources as ECU traffic."""
from unittest import TestCase

from core.can.dbc_tx import compile_tx
from core.can.frame import CanFrame
from simulation.transports.restbus import ReplayFrame, Restbus, Route
from simulation.transports.virtual_can import BusProfile, VirtualCan

CLASSIC = '''BO_ 1024 Slow: 8 Ext
 SG_ Code : 0|8@1+ (1,0) [0|255] "" ECU
'''
FD = '''BO_ 2147483939 Wide: 64 Ext
 SG_ Code : 504|8@1+ (1,0) [0|255] "" ECU
'''
MS = 1_000_000


class RestbusTest(TestCase):
    def exercise(self):
        classic, wide = compile_tx(CLASSIC, 'Slow'), compile_tx(FD, 'Wide', fd=True, brs=True)
        profiles = [BusProfile(1_000_000, 4_000_000, 4)] * 3 + [
            BusProfile(1_000_000, 4_000_000, 4, loss_ppm=1_000_000)]
        owner = 'restbus:sensors'
        bus = VirtualCan(13, profiles, {(bus, codec.identifier, codec.extended): owner
                                      for bus, codec in enumerate((classic, classic, wide, wide))}
                         | {(0, 256, False): 'ecu'})
        restbus = Restbus(bus, seed=19)
        key = restbus.configure(Route(0, owner, classic, MS, interval_ns=2 * MS, jitter_ns=20_000),
                                {'Code': 1}, start_ns=MS)
        ev = restbus.configure(Route(1, owner, classic, MS, min_event_ns=MS), {'Code': 2})
        fd = restbus.configure(Route(2, owner, wide, MS, interval_ns=2 * MS), {'Code': 3}, start_ns=MS)
        with self.assertRaises(PermissionError):
            restbus.configure(Route(3, 'restbus:unknown', wide, MS, min_event_ns=MS), {'Code': 3})
        restbus.trigger(ev, MS)
        with self.assertRaisesRegex(ValueError, 'rate or capacity'):
            restbus.trigger(ev, MS + 1)
        restbus.trigger(ev, 2 * MS, {'Code': 12})
        replay = ReplayFrame(0, 3, wide.encode({'Code': 7}))
        with self.assertRaisesRegex(ValueError, 'capacity'):
            restbus.replay(owner, [replay] * 257, start_ns=MS, deadline_ns=MS)
        restbus.replay(owner, [replay, replay], start_ns=MS, deadline_ns=MS)
        bus.submit(0, 'ecu', CanFrame(256, b'', 0), MS, 2 * MS)
        bus.schedule_bus_state(2, 2 * MS, off=True)
        bus.schedule_bus_state(2, 4 * MS, off=False)
        events = list(restbus.advance(4 * MS))
        restbus.enable(key, False)
        restbus.update(fd, {'Code': 42})
        before_resume = list(restbus.advance(7 * MS))
        self.assertFalse(any(event.bus == 0 for event in before_resume))
        restbus.enable(key, True, resume_ns=8 * MS)
        events.extend(before_resume)
        events.extend(restbus.advance(9 * MS))
        sent = [event for event in events if event.state == 'SENT']
        self.assertEqual({event.bus for event in sent}, {0, 1, 2, 3})
        self.assertEqual([event.request.owner for event in sent if event.bus == 0][:2], ['ecu', owner])
        cyclic = [event.request.earliest_ns for event in sent if event.bus == 0 and event.request.owner == owner]
        self.assertTrue(1_980_000 <= cyclic[1] - cyclic[0] <= 2_020_000)
        self.assertEqual(cyclic[-1], 8 * MS)
        self.assertEqual([event.request.frame.payload[0] for event in sent if event.bus == 1], [2, 12])
        self.assertTrue(any(event.state == 'BUS_OFF' for event in events))
        self.assertTrue(any(event.state == 'RECOVERED' for event in events))
        self.assertEqual([event.request.frame.payload[-1] for event in sent if event.bus == 2], [3, 42, 42])
        self.assertEqual([event.rx for event in sent if event.bus == 3], ['RX_LOST', 'RX_LOST'])
        return events

    def test_seeded_four_bus_routes_arbitration_loss_and_replay(self):
        self.assertEqual(self.exercise(), self.exercise())
