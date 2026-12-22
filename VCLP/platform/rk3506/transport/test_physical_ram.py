"""Host qualification of physical scope using seed fixtures and actual FIT helpers."""
import hashlib
import json
from pathlib import Path
import tempfile
import socket
import struct
import threading
import unittest
from unittest.mock import patch
from uuid import UUID

from services.deployment.bench_owner import open_ram_owner
from services.deployment.manifest import admit_deployment
from services.deployment.physical_ram import PhysicalRamDeployment, RamRuntime
from services.deployment.staging import ComponentStaging
from vclp_rk3506_link import Link, load
from vclp_rk3506_transport import Receipt, RamTransport
import test_rk3506_transport as seed
from test_rk3506_transport import Client, Clock, OLD, OLD_FIT
from physical_bench import BenchServer, dispatch, query

TX = UUID('11111111-2222-4333-8444-555555555555')


class PhysicalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        seed.TestTransport.setUpClass()
        cls.base, cls.fit, cls.digest = seed.TestTransport.base, seed.TestTransport.fit, seed.TestTransport.digest

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        metadata = b'fixture metadata'
        extra = hashlib.sha256(metadata).hexdigest()
        self.staging = ComponentStaging(self.root/'staging', {self.digest:len(self.fit),extra:len(metadata)})
        for digest, raw in ((self.digest,self.fit),(extra,metadata)):
            self.staging.upload_chunk(digest,0,raw)
        self.raw = json.dumps(dict(deployment_id='sha256:'+'1'*64,project_id=str(UUID(int=2)),
                                  variant_id=str(UUID(int=3)),catalog_hash='sha256:'+'4'*64,
                                  hardware_profile='VCLP-P1',abi={'major':1,'minor':2},
                                  components={'RT_A':{'firmware':'sha256:'+self.digest,'apps':[]}},
                                  dataset='sha256:'+extra,logging='sha256:'+extra,resources='sha256:'+extra)).encode()
        self.owner = 'owner-first'
        self.allowed = True
        self.trusted = True
        self.resources = True
        self.clock = Clock()
        self.journal = self.root/'owner.json'
        self.receipt = Receipt(self.root/('owner.json.ram-'+TX.hex+'.json'))
        self.client = Client(self.digest,self.receipt)
        self.client.new_boot = (TX.bytes,2)
        self.transfer_timeout = False
        self.not_ready = False
        self.link = Link.__new__(Link)
        self.link.client, self.link.base, self.link.target = self.client, self.base, 'RT-A'
        self.link._transport = lambda: RamTransport(self.client,self.base,server_factory=self.server,
                                                     sleep=self.clock.sleep,clock=self.clock.now)
        self.coordinator = self.reopen()
        self.patcher = patch('services.deployment.physical_ram.uuid4',return_value=TX)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def server(self, wire, wait):
        test = self
        class Server:
            def __enter__(self):
                assert test.base.unpack(wire,1,test.client.cid) == (TX.bytes,bytes.fromhex(test.digest))
                assert json.loads(test.journal.read_bytes())['state'] == 'IN_DOUBT'
                assert json.loads(test.journal.read_bytes())['ram']['transaction'] == TX.hex
                if test.not_ready:
                    raise TimeoutError('no LISTEN')
                return self
            def transferred(self):
                if test.transfer_timeout:
                    raise TimeoutError('no transfer completion')
            def __exit__(self,*_): pass
        return Server()

    def authorize(self, actor, action, resource):
        return self.allowed and actor == 'operator'

    def admit(self, actor, raw):
        return admit_deployment(raw, actor=actor,authorize=self.authorize,hardware='VCLP-P1',catalog='4'*64,
                                abi=(1,2),staging=self.staging,verify_bundle=lambda *_:self.trusted,
                                admit_resources=lambda *_:self.resources)

    def reopen(self):
        return PhysicalRamDeployment(self.journal, authorize=self.authorize,admit=self.admit,
                                     runtime=RamRuntime(self.link,self.staging,wait=5,runtime_wait=5),
                                     read_incarnation=lambda:self.owner)

    def activate(self):
        return self.coordinator.activate_ram('operator',self.raw,confirmed=True)

    def reconcile(self):
        return self.coordinator.reconcile_ram('operator',self.raw)

    def assert_uncertain(self):
        state=self.coordinator.status()
        self.assertEqual(state['state'],'IN_DOUBT')
        self.assertIsNone(state['active'])
        self.assertIsNone(state['previous_good'])
        self.assertNotIn('active_generation',state)

    def test_success_and_scope(self):
        result=self.activate()
        self.assertEqual(result['state'],'RAM_VERIFIED')
        self.assertEqual(result['ram']['transaction'],TX.hex)
        self.assertEqual(result['ram']['receipt'],self.receipt.path.name)
        self.assertEqual(self.receipt.read()['state'],'VERIFIED_RAM_RUNNING')
        self.assertIsNone(result['active']); self.assertIsNone(result['previous_good'])
        self.assertIsNone(result['project_generation']); self.assertFalse(result['project_activation'])
        self.assertEqual(self.client.ops.count(4),1)

    def test_lost_ack_recovery_new_owner(self):
        self.client.lost_ack=self.client.offline=True
        self.assertEqual(self.activate()['state'],'IN_DOUBT')
        self.owner='owner-after-restart'; self.coordinator=self.reopen()
        self.client.offline=False; self.client.ops.clear()
        result=self.reconcile()
        self.assertEqual(result['state'],'RAM_VERIFIED')
        self.assertEqual(result['owner_at_activation'],'owner-first')
        self.assertEqual(result['owner_at_verification'],'owner-after-restart')
        self.assertEqual(set(self.client.ops),{'status'})

    def test_restart_after_commit_interrupt(self):
        self.client.crash=True
        with self.assertRaises(KeyboardInterrupt): self.activate()
        self.assert_uncertain()
        self.owner='owner-after-crash'; self.coordinator=self.reopen()
        self.client.ops.clear()
        self.assertEqual(self.reconcile()['state'],'RAM_VERIFIED')
        self.assertEqual(set(self.client.ops),{'status'})

    def test_wrong_transaction_fit_boot_heartbeat(self):
        # Distinct fixtures exercise four failure modes through the coordinator.
        for name in ('bad_tx','bad_fit','bad_boot','stall'):
            with self.subTest(name=name):
                setattr(self.client,name,True)
                self.assertEqual(self.activate()['state'],'IN_DOUBT')
                self.assert_uncertain()
                self.assertEqual(self.client.ops.count(4),1)
                self.journal.unlink(); self.receipt.path.unlink()
                self.client=Client(self.digest,self.receipt); self.link.client=self.client
                self.coordinator=self.reopen()

    def test_fenced_pending_no_second_activation(self):
        self.client.offline=True; self.activate(); self.client.ops.clear()
        with self.assertRaises(RuntimeError): self.activate()
        self.assertEqual(self.client.ops,[])

    def test_receipt_mismatch_no_readback(self):
        self.client.offline=True; self.activate()
        data=self.receipt.read(); data['component_sha256']='a'*64; self.receipt.save(data)
        self.client.ops.clear()
        self.assertEqual(self.reconcile()['state'],'IN_DOUBT')
        self.assertEqual(self.client.ops,[])

    def test_missing_receipt_fails_closed(self):
        self.client.offline=True; self.activate(); self.receipt.path.unlink()
        self.client.ops.clear(); self.assertEqual(self.reconcile()['state'],'IN_DOUBT')
        self.assertEqual(self.client.ops,[])

    def test_prepared_receipt_no_reboot(self):
        self.not_ready=True
        with self.assertRaises(TimeoutError): self.activate()
        self.assert_uncertain(); self.assertEqual(self.receipt.read()['state'],'PREPARED')
        self.client.ops.clear(); self.assertEqual(self.reconcile()['state'],'IN_DOUBT')
        self.assertEqual(self.client.ops,[])

    def test_manifest_bytes_bound(self):
        self.client.offline=True; self.activate(); self.client.ops.clear()
        self.raw += b' '
        with self.assertRaises(ValueError): self.reconcile()
        self.assertEqual(self.client.ops,[])

    def test_no_operator_confirmation(self):
        with self.assertRaises(PermissionError): self.coordinator.activate_ram('operator',self.raw)
        self.assertEqual(self.client.ops,[])

    def test_admission_boundaries(self):
        for name in ('allowed','trusted','resources'):
            with self.subTest(name=name):
                setattr(self,name,False)
                with self.assertRaises((PermissionError,ValueError)): self.activate()
                setattr(self,name,True)
        self.assertEqual(self.client.ops,[])
        self.assertEqual(self.coordinator.status()['state'],'IDLE')

    def test_wrong_target_or_app_group(self):
        for group in ('RT_B','Linux','apps'):
            with self.subTest(group=group):
                data=json.loads(self.raw)
                if group == 'apps': data['components']['RT_A']['apps']=['sha256:'+self.digest]
                else:
                    component=data['components'].pop('RT_A')
                    if group=='Linux': component['image']=component.pop('firmware')
                    data['components'][group]=component
                with self.assertRaises(ValueError):
                    self.coordinator.activate_ram('operator',json.dumps(data).encode(),confirmed=True)
        self.assertEqual(self.client.ops,[])

    def test_same_fit_changed_boot_before_activation(self):
        old_prepare=self.coordinator.runtime.prepare
        def prepare(manifest):
            result=old_prepare(manifest)
            old_status=self.client.status
            def changed(bound=None):
                status,boot=old_status(bound)
                return status,(OLD[0],OLD[1]+1)
            self.client.status=changed
            return result
        self.coordinator.runtime.prepare=prepare
        with self.assertRaises(ValueError): self.activate()
        self.assert_uncertain(); self.assertNotIn(4,self.client.ops)

    def test_current_verified_boot_not_reused(self):
        self.activate(); self.client.new_boot=(TX.bytes,3)
        self.client.ops.clear(); self.assertEqual(self.reconcile()['state'],'IN_DOUBT')
        self.assertEqual(set(self.client.ops),{'status'})

    def test_staged_artifact_tampering(self):
        self.staging.verify_component(self.digest).write_bytes(b'tampered')
        with self.assertRaises(ValueError): self.activate()
        self.assertEqual(self.coordinator.status()['state'],'IDLE')
        self.assertEqual(self.client.ops,[])

    def test_target_cid_changed_before_activation(self):
        old_prepare=self.coordinator.runtime.prepare
        def prepare(manifest):
            result=old_prepare(manifest)
            self.client.cid=bytes.fromhex('43'*32)
            return result
        self.coordinator.runtime.prepare=prepare
        with self.assertRaises(ValueError): self.activate()
        self.assert_uncertain(); self.assertNotIn(4,self.client.ops)

    def test_project_calls_refused(self):
        for name in ('activate','reconcile','rollback','recover_failed_start'):
            with self.assertRaises(NotImplementedError): getattr(self.coordinator,name)('operator',self.raw)
        self.assertEqual(self.client.ops,[])

    def test_owner_change_requires_fresh_readback(self):
        old_activate=self.coordinator.runtime.activate_at_boundary
        def activate(prepared,receipt):
            value=old_activate(prepared,receipt)
            self.owner='owner-after-activation'
            return value
        self.coordinator.runtime.activate_at_boundary=activate
        self.assertEqual(self.activate()['state'],'IN_DOUBT')
        self.assertEqual(self.receipt.read()['state'],'VERIFIED_RAM_RUNNING')
        self.coordinator=self.reopen(); self.client.ops.clear()
        self.assertEqual(self.reconcile()['state'],'RAM_VERIFIED')
        self.assertEqual(set(self.client.ops),{'status'})

    def test_read_only_real_udp_parser(self):
        import os
        import vclp_rk3506_link as link_module
        cli, base=load(Path(os.environ.get('VCLP_RK3506_TOOLS', str(link_module.HERE))))
        wire_client=cli.Client.__new__(cli.Client)
        wire_client.target='RT-A'; wire_client.role=1; wire_client.ip='127.0.0.1'
        wire_client.cid=bytes.fromhex('42'*32); wire_client.timeout=.3
        link=Link.__new__(Link); link.client=wire_client; link.target='RT-A'
        ops=[]; failures=[]
        with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
            sock.bind(('127.0.0.1',0)); sock.settimeout(3)
            cli.HOST='127.0.0.1'; cli.PORT=sock.getsockname()[1]
            def responder():
                try:
                    for heartbeat in (11,12):
                        packet,peer=sock.recvfrom(1024)
                        magic,version,op,role,rc,nonce,cid,txn,epoch,arg,token=cli.HDR.unpack(packet)
                        ops.append(op)
                        assert (magic,version,op,role,cid)==(cli.MAGIC,1,1,1,wire_client.cid)
                        assert (txn,epoch)==((bytes(16),0) if heartbeat==11 else OLD)
                        fields=dict(platform=1,workers=1,ready=1,source=0,healthy=7,
                                    hb0=heartbeat,hb1=heartbeat,hb2=heartbeat)
                        body=bytes.fromhex(OLD_FIT)+struct.pack('>'+str(len(cli.FIELDS))+'I',
                                                               *(fields.get(k,0) for k in cli.FIELDS))
                        def response(response_cid):
                            correct = response_cid == cid
                            return cli.HDR.pack(magic,1,op|128,role,0,nonce,response_cid,
                                                OLD[0],OLD[1] if correct else OLD[1]+1,0,bytes(16)) + (body if correct else bytes(32)+body[32:])
                        sock.sendto(response(bytes(32)),peer)  # wrong identity AND wrong boot/FIT
                        sock.sendto(response(cid),peer)
                except BaseException as error:
                    failures.append(error)
            worker=threading.Thread(target=responder); worker.start()
            try:
                result=link.probe()
            finally:
                worker.join(4)
        self.assertEqual(failures,[]); self.assertFalse(worker.is_alive())
        self.assertEqual(ops,[1,1]); self.assertEqual(result['status']['fit_sha256'],OLD_FIT)
        self.assertEqual(result['boot']['transaction'],OLD[0].hex())
        self.assertTrue(result['heartbeats_progressing'])

    def test_bench_service_read_only(self):
        for command in ('hello','deploy-activate','reboot','status','can-read'):
            self.assertEqual(dispatch(self.link,{'command':command})['error']['code'],'ACCESS_DENIED')
        self.assertEqual(self.client.ops,[])
        with BenchServer(self.link,0) as server:
            worker=threading.Thread(target=server.handle_request)
            worker.start()
            result=query(server.server_address[1]); worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(result['firmware'],OLD_FIT)
        self.assertIsNone(result['generation']); self.assertIsNone(result['catalog_hash'])
        self.assertTrue(result['heartbeats_progressing']); self.assertEqual(set(self.client.ops),{'status'})


class BenchRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.registry = Path(temp.name) / 'identity.json'
        self.registry.write_text('{}')

    def test_locked_coordinator_recovers_without_reboot(self):
        fixture = PhysicalTests()
        fixture.setUpClass()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.link.registry = self.registry
        def admit(actor, raw, staging):
            return admit_deployment(
                raw, actor=actor, authorize=fixture.authorize, hardware='VCLP-P1',
                catalog='4'*64, abi=(1, 2), staging=staging,
                verify_bundle=lambda *_: fixture.trusted,
                admit_resources=lambda *_: fixture.resources)
        def opened():
            return open_ram_owner(self.registry, fixture.journal, fixture.link,
                                  fixture.staging.components, authorize=fixture.authorize,
                                  admit=admit, wait=5, runtime_wait=5)
        with opened() as owner:
            for digest in fixture.staging.components:
                raw = fixture.staging.verify_component(digest).read_bytes()
                owner.runtime.staging.upload_chunk(digest, 0, raw)
            fixture.client.lost_ack = fixture.client.offline = True
            self.assertEqual(owner.activate_ram('operator', fixture.raw, confirmed=True)['state'],
                             'IN_DOUBT')
            first = owner.read_incarnation()
        fixture.client.offline = False
        fixture.client.ops.clear()
        with opened() as owner:
            result = owner.reconcile_ram('operator', fixture.raw)
            self.assertEqual(result['state'], 'RAM_VERIFIED')
            self.assertEqual(result['owner_at_activation'], first)
            self.assertNotEqual(result['owner_at_verification'], first)
            self.assertEqual(set(fixture.client.ops), {'status'})
            self.assertFalse(result['project_activation'])


if __name__ == '__main__': unittest.main()
