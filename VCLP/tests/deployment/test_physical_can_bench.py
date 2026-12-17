"""Read-only CAN tap tests through the existing bench service and Link parser."""
import struct
import threading
import unittest
from unittest.mock import patch

from physical_bench import BenchServer, dispatch, query
from vclp_rk3506_link import DIAG, RAW, Link
from test_rk3506_transport import Client, NEW, OLD, OLD_FIT

FIT = '90'*32
BOOT = {'transaction':NEW[0].hex(),'boot_epoch':NEW[1]}


def request(after=0, limit=8):
    return {'command':'can-read','boot':dict(BOOT),'after':after,'limit':limit}


def record(seq, latest, *, bus=0, ident=0x321, dlc=8, flags=0, payload=bytes(range(8)), c0=None):
    c0 = latest if c0 is None else c0
    return (DIAG.pack(max(1,latest-127),latest,c0,latest-c0,0,0,0,3,0,0,seq*24)
            + RAW.pack(seq,0,ident,bus,dlc,len(payload),flags,1,0,0,0)
            + payload + bytes((-len(payload)) % 4))


class CanClient(Client):
    def __init__(self):
        super().__init__(FIT,None)
        self.committed = True
        self.responses = {}
        self.reset_after_record = False

    def healthy(self, status):
        return all(status[k] == 1 for k in ('platform','workers','ready')) and status['healthy'] == 7

    def request(self, op, boot, **kwargs):
        self.ops.append(op)
        if op != 5 or boot != NEW:
            raise AssertionError('unexpected operation or boot')
        rc, body = self.responses[kwargs['arg']]
        if self.reset_after_record:
            self.new_boot = OLD
        return rc,boot,0,bytes(16),body


class CanBenchTests(unittest.TestCase):
    def setUp(self):
        self.client = CanClient()
        self.link = Link.__new__(Link)
        self.link.client, self.link.target = self.client,'RT-A'

    def read(self, req=None, fit=FIT):
        return dispatch(self.link, req or request(), fit)

    def test_default_does_not_enable_can(self):
        self.assertEqual(dispatch(self.link,request())['error']['code'],'ACCESS_DENIED')
        self.assertEqual(self.client.ops,[])

    def test_old_firmware_never_queried_with_op5(self):
        self.client.committed = False
        self.assertIn('error',self.read())
        self.assertNotIn(5,self.client.ops)

    def test_wrong_fit_never_queried_with_op5(self):
        self.assertIn('error',self.read(fit=OLD_FIT))
        self.assertNotIn(5,self.client.ops)

    def test_invalid_request_never_contacts_target(self):
        for req in (request(limit=9),request(after=-1),request(limit=True),
                    request() | {'boot':{'transaction':'0'*32,'boot_epoch':1}},
                    request() | {'boot':{'transaction':12,'boot_epoch':1}},
                    request() | {'unexpected':True}):
            self.assertIn('error',self.read(req))
        self.assertEqual(self.client.ops,[])

    def test_mixed_classic_and_fd_over_actual_local_tcp(self):
        self.client.responses = {0:(0,record(1,2,c0=1)),
                                 1:(0,record(2,2,bus=1,ident=0x18DAF110,dlc=15,flags=7,
                                             payload=bytes(range(64)),c0=1)),
                                 2:(1,DIAG.pack(1,2,1,1,0,0,0,3,0,0,0))}
        with BenchServer(self.link,0,can_fit=FIT) as server:
            thread=threading.Thread(target=server.handle_request)
            thread.start()
            try:
                result=query(server.server_address[1],request())
            finally:
                thread.join(3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result['cursor'],2)
        self.assertEqual(result['observed_bus_counts'],[1,1,0,0])
        a,b=result['frames']
        self.assertFalse(a['fd']); self.assertEqual(a['identifier'],0x321)
        self.assertTrue(b['fd'] and b['brs'] and b['ide']); self.assertEqual(b['length'],64)
        self.assertEqual(b['payload'],bytes(range(64)).hex())
        self.assertEqual(b['timestamp_quality'],'LOCAL_FIFO_SERVICE_APPROX')
        self.assertIsNone(b['esi']); self.assertIsNone(result['bus_load'])
        self.assertEqual(self.client.ops,['status',5,5,5,'status'])

    def test_ring_gap_reported_not_hidden(self):
        self.client.responses = {0:(2,record(3,130))}
        result=self.read(request(limit=1))['result']
        self.assertEqual(result['overwritten_before_filter'],2)
        self.assertEqual(result['cursor'],3)

    def test_bad_payload_rejected(self):
        self.client.responses = {0:(0,record(1,1,dlc=15,flags=2,payload=b'bad'))}
        self.assertIn('error',self.read(request(limit=1)))

    def test_boot_changes_during_read_rejected(self):
        self.client.responses = {0:(0,record(1,1))}
        self.client.reset_after_record=True
        self.assertIn('error',self.read(request(limit=1)))
        self.assertEqual(self.client.ops,['status',5,'status'])

    def test_capability_is_not_claimed_on_persistent_seed(self):
        self.client.committed=False
        with patch('vclp_rk3506_link.time.sleep'):
            info=dispatch(self.link,{'command':'identify'},FIT)['result']
        self.assertEqual(info['capabilities'],['physical-read-only'])

    def test_no_write_command(self):
        for cmd in ('reboot','deploy-activate','can-tx','hello'):
            self.assertEqual(dispatch(self.link,{'command':cmd},FIT)['error']['code'],'ACCESS_DENIED')
        self.assertEqual(self.client.ops,[])
