"""Deterministic host tests: real pinned FIT helpers, fake management/TFTP I/O."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from uuid import UUID

import vclp_rk3506_link as link
from vclp_rk3506_transport import RamTransport, Receipt, TftpServer

TX = UUID('11111111-2222-4333-8444-555555555555')
OLD = (bytes.fromhex('ab'*16), 1)
NEW = (TX.bytes, 2)
OLD_FIT = '12'*32


class Clock:
    def __init__(self): self.t = 0
    def sleep(self, duration): self.t += duration
    def now(self): return self.t


class Client:
    target = 'RT-A'
    role = 1
    cid = bytes.fromhex('42'*32)
    def __init__(self, fit, receipt):
        self.fit, self.receipt = fit, receipt
        self.ops = []
        self.committed = False
        self.lost_ack = self.offline = self.bad_tx = self.bad_fit = self.bad_boot = self.stall = False
        self.crash = False
        self.new_boot = NEW
        self.hb = 0
    def healthy(self, status):
        return self.legacy_healthy(status)
    def status(self, bound=None):
        self.ops.append('status')
        if self.committed and self.offline: raise TimeoutError('no target')
        boot = OLD if not self.committed or self.bad_boot else (bytes.fromhex('cd'*16), 2) if self.bad_tx else self.new_boot
        if bound is not None and boot != bound: raise TimeoutError('wrong boot')
        if not (self.committed and self.stall): self.hb += 1
        return dict(platform=1,workers=1,ready=1,healthy=7,fatal=0,can=1,err0=0,err1=0,err2=0,
                    source=int(self.committed),fit_sha256=(OLD_FIT if not self.committed or self.bad_fit else self.fit),
                    hb0=self.hb,hb1=self.hb,hb2=self.hb,transaction=boot[0].hex(),boot_epoch=boot[1]),boot
    def request(self, op, boot, **kwargs):
        self.ops.append(op)
        assert boot == OLD
        if op == 3: return 0,boot,0,b't'*16,b''
        assert op == 4 and kwargs['attempts'] == 1 and kwargs['token'] == b't'*16
        assert self.receipt.read()['state'] == 'IN_DOUBT'
        self.committed = True
        if self.crash: raise KeyboardInterrupt('simulated owner loss')
        if self.lost_ack: raise TimeoutError('lost ACK')
        return 0,boot,0,b't'*16,b''


class Server:
    def __init__(self, fixture, wire):
        self.fixture, self.wire = fixture, wire
    def __enter__(self):
        assert self.fixture.base.unpack(self.wire,1,self.fixture.client.cid) == (TX.bytes,bytes.fromhex(self.fixture.digest))
        if self.fixture.not_ready: raise TimeoutError('no LISTEN')
        return self
    def transferred(self):
        if self.fixture.transfer_timeout: raise TimeoutError('no completion log')
    def __exit__(self, *_): pass


class TestTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cli, cls.base = link.load(Path(os.environ.get("VCLP_RK3506_TOOLS", str(link.HERE))))
        Client.legacy_healthy = cli.Client.healthy
        cls.fit = cls.base.canonical([b'VCLPMG02 [R02B-READY]',b'fixture core 1',b'fixture core 2'])
        cls.digest = hashlib.sha256(cls.fit).hexdigest()
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.receipt = Receipt(Path(self.tmp.name)/'tx.json')
        self.client = Client(self.digest,self.receipt)
        self.clock = Clock()
        self.not_ready = self.transfer_timeout = False
        self.transport = self.new_transport()
    def new_transport(self):
        return RamTransport(self.client,self.base,server_factory=lambda wire, wait:Server(self,wire),sleep=self.clock.sleep,clock=self.clock.now)
    def activate(self):
        return self.transport.activate(transaction=TX,fit=self.fit,component_sha256=self.digest,expected_fit=OLD_FIT,receipt=self.receipt,wait=5,runtime_wait=5)
    def check_uncertain(self):
        self.assertEqual(self.activate()['state'],'IN_DOUBT')
        self.assertEqual(self.client.ops.count(4),1)
    def test_success(self):
        result=self.activate()
        self.assertEqual(result['state'],'VERIFIED_RAM_RUNNING')
        self.assertTrue(result['commit_acknowledged'] and result['transfer_observed'])
        self.assertEqual(result['verified_boot'],{'transaction':TX.hex,'boot_epoch':2})
    def test_wrong_transaction(self):
        self.client.bad_tx=True; self.check_uncertain()
    def test_wrong_fit(self):
        self.client.bad_fit=True; self.check_uncertain()
    def test_old_boot(self):
        self.client.bad_boot=True; self.check_uncertain()
    def test_heartbeat_stall(self):
        self.client.stall=True; self.check_uncertain()
    def test_tftp_not_ready(self):
        self.not_ready=True
        with self.assertRaises(TimeoutError): self.activate()
        self.assertEqual(self.receipt.read()['state'],'PREPARED')
        self.assertNotIn(4,self.client.ops)
    def test_transfer_timeout_no_runtime(self):
        self.transfer_timeout=True; self.client.offline=True; self.check_uncertain()
        self.assertFalse(self.receipt.read()['transfer_observed'])
    def test_lost_ack_verified(self):
        self.client.lost_ack=True
        result=self.activate()
        self.assertEqual(result['state'],'VERIFIED_RAM_RUNNING')
        self.assertFalse(result['commit_acknowledged'])
        self.assertEqual(self.client.ops.count(4),1)
    def test_lost_ack_uncertain(self):
        self.client.lost_ack=self.client.offline=True; self.check_uncertain()
    def test_reconcile_read_only(self):
        self.client.offline=True; self.check_uncertain()
        self.client.offline=False; self.client.ops.clear()
        result=self.transport.reconcile(transaction=TX,receipt=self.receipt,runtime_wait=5)
        self.assertEqual(result['state'],'VERIFIED_RAM_RUNNING')
        self.assertEqual(set(self.client.ops),{'status'})
    def test_restart_recovery(self):
        self.client.crash=True
        with self.assertRaises(KeyboardInterrupt): self.activate()
        self.assertEqual(self.receipt.read()['state'],'IN_DOUBT')
        self.client.ops.clear()
        result=self.new_transport().reconcile(transaction=TX,receipt=Receipt(self.receipt.path),runtime_wait=5)
        self.assertEqual(result['state'],'VERIFIED_RAM_RUNNING')
        self.assertEqual(set(self.client.ops),{'status'})
    def test_receipt_wrong_uuid(self):
        self.client.offline=True; self.check_uncertain()
        self.client.ops.clear()
        with self.assertRaises(ValueError):
            self.new_transport().reconcile(transaction=UUID(int=7),receipt=self.receipt,runtime_wait=5)
        self.assertEqual(self.client.ops,[])
    def test_repeated_activation_refused(self):
        self.client.offline=True; self.check_uncertain()
        self.client.offline=False; self.client.bad_boot=True; self.client.bad_fit=True
        self.client.ops.clear()
        with self.assertRaises(FileExistsError): self.activate()
        self.assertNotIn(4,self.client.ops)
    def test_transfer_log_missing_but_runtime_verified(self):
        self.transfer_timeout=True
        result=self.activate()
        self.assertEqual(result['state'],'VERIFIED_RAM_RUNNING')
        self.assertFalse(result['transfer_observed'])
    def test_changed_verified_boot_is_not_current_success(self):
        self.assertEqual(self.activate()['state'],'VERIFIED_RAM_RUNNING')
        self.client.new_boot=(TX.bytes,3)
        self.client.ops.clear()
        self.assertEqual(self.new_transport().reconcile(transaction=TX,receipt=self.receipt,runtime_wait=5)['state'],'IN_DOUBT')
        self.assertEqual(set(self.client.ops),{'status'})
    def test_subprocess_server_lifecycle(self):
        # Local child process only; no socket, no real TFTP server or target.
        tools=Path(self.tmp.name)
        (tools/'vclp_011a_r02a_stage_fix.py').write_text(
            "import sys,pathlib\nprint('LISTEN fixture',flush=True)\n"
            "p=pathlib.Path(sys.argv[sys.argv.index('--bundle')+1])\n"
            "print('SERVER TRANSFER COMPLETE bytes='+str(len(p.read_bytes()))+' fixture',flush=True)\n")
        with TftpServer(tools,tools/'registry.json','RT-A',b'fixture',5) as server:
            server.transferred()
        self.assertIsNotNone(server.process.poll())
    def test_subprocess_server_exit_before_ready(self):
        tools=Path(self.tmp.name)
        (tools/'vclp_011a_r02a_stage_fix.py').write_text("raise SystemExit(1)\n")
        with self.assertRaises(TimeoutError):
            with TftpServer(tools,tools/'registry.json','RT-A',b'fixture',5):
                self.fail('unexpected ready')
    def test_original_fit_validation(self):
        image=Path(self.tmp.name)/'test.img'; image.write_bytes(self.fit)
        evidence, raw=link.validate_firmware(self.base,image,self.digest)
        self.assertEqual(raw,self.fit)
        self.assertEqual(evidence['fit_sha256'],self.digest)
        self.assertFalse(evidence['project_activation_available'])
        with self.assertRaises(ValueError): link.validate_firmware(self.base,image,'00'*32)


if __name__ == '__main__': unittest.main()
