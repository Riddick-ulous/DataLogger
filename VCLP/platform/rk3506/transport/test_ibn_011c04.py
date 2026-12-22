"""IBN runner regression with exact reviewed AMP and simulated target/TFTP."""
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import ibn_011c04 as ibn
import test_rk3506_transport as seed
from services.deployment.staging import ComponentStaging
from vclp_rk3506_link import Link, load
from vclp_rk3506_transport import RamTransport, Receipt


class IBNTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tools=Path(os.environ['VCLP_RK3506_TOOLS'])
        cls.image=Path(os.environ['VCLP_011C_IMAGE'])
        cli,cls.base=load(cls.tools)
        seed.Client.legacy_healthy=cli.Client.healthy

    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.registry=self.root/'identity.json';self.registry.write_text('{}')
        self.state=self.root/'state'
        self.args=SimpleNamespace(tools=self.tools,image=self.image,registry=self.registry,
                                  state_dir=self.state,expected_cid='42'*32,expected_epoch=1,
                                  mode='activate',confirm=True)
        self.receipt=Receipt(self.state/('owner.json.ram-'+seed.TX.hex+'.json'))
        self.client=seed.Client(ibn.FIT,self.receipt)
        self.link=Link.__new__(Link)
        self.link.client,self.link.target,self.link.base,self.link.registry=self.client,'RT-A',self.base,self.registry
        self.clock=seed.Clock();self.not_ready=self.transfer_timeout=False;self.digest=ibn.FIT
        self.link._transport=lambda: RamTransport(self.client,self.base,server_factory=lambda wire,wait:seed.Server(self,wire),sleep=self.clock.sleep,clock=self.clock.now)
        for p in (patch('ibn_011c04.Link',return_value=self.link),
                  patch('services.deployment.physical_ram.uuid4',return_value=seed.TX),
                  patch.object(seed,'OLD',(bytes(16),1)),patch.object(seed,'OLD_FIT',ibn.SEED),
                  patch('vclp_rk3506_link.time.sleep')):
            p.start();self.addCleanup(p.stop)

    def test_exact_candidate_and_nonproject_policy(self):
        policy=ibn.BenchPolicy(self.base,self.image,activate=False)
        staging=ComponentStaging(self.root/'stage',policy.sizes)
        policy.stage(staging)
        m=policy.admit(ibn.ACTOR,policy.raw,staging)
        self.assertEqual(m.components,(('RT_A',ibn.COMPONENT,()),))
        self.assertEqual(m.abi,(0,0))
        self.assertFalse(policy.authorize(ibn.ACTOR,'activate',policy.identity))
        self.assertFalse(policy.authorize('reader','verify',policy.identity))
        with self.assertRaises(PermissionError): policy.admit(ibn.ACTOR,policy.raw+b' ',staging)

    def test_modified_candidate_rejected(self):
        bad=self.root/'bad.img';bad.write_bytes(self.image.read_bytes()+b'x')
        with self.assertRaises(ValueError): ibn.BenchPolicy(self.base,bad)

    def test_one_activation_and_no_repeat(self):
        r=ibn.run(self.args)
        self.assertEqual(r['state'],'RAM_VERIFIED')
        self.assertEqual(self.client.ops.count(4),1)
        self.assertFalse(r['coordinator']['project_activation'])
        self.client.ops.clear()
        with self.assertRaises(ValueError): ibn.run(self.args)
        self.assertEqual(self.client.ops,[])

    def test_uncertain_then_read_only_reconcile(self):
        self.client.lost_ack=self.client.offline=True
        r=ibn.run(self.args);self.assertEqual(r['state'],'IN_DOUBT')
        self.assertEqual(self.client.ops.count(4),1)
        self.client.offline=False;self.client.ops.clear();self.args.mode='reconcile';self.args.confirm=False
        r=ibn.run(self.args);self.assertEqual(r['state'],'RAM_VERIFIED')
        self.assertEqual(set(self.client.ops),{'status'})

    def test_wrong_boot_stops_before_reboot(self):
        self.args.expected_epoch=2
        with self.assertRaises(ValueError): ibn.run(self.args)
        self.assertNotIn(3,self.client.ops);self.assertNotIn(4,self.client.ops)

    def test_wrong_enrollment_stops_before_network(self):
        self.args.expected_cid='24'*32
        with self.assertRaises(ValueError): ibn.run(self.args)
        self.assertEqual(self.client.ops,[])

    def test_no_confirmation_stops_before_network(self):
        self.args.confirm=False
        with self.assertRaises(ValueError): ibn.run(self.args)
        self.assertEqual(self.client.ops,[])

    def test_reconcile_without_journal_no_network(self):
        self.args.mode='reconcile'
        with self.assertRaises(ValueError): ibn.run(self.args)
        self.assertEqual(self.client.ops,[])

    def test_can_only_after_verified_current_boot(self):
        self.assertEqual(ibn.run(self.args)['state'],'RAM_VERIFIED')
        self.args.mode='can-check';self.client.ops.clear()
        with patch.object(self.link,'can_read',return_value={'diagnostics':{'live_mask':3}}) as op:
            r=ibn.run(self.args)
            self.assertTrue(r['live_mask_pass']);op.assert_called_once()
            self.client.bad_fit=True
            with self.assertRaises(ValueError): ibn.run(self.args)
            self.assertEqual(op.call_count,1)
        self.assertEqual(set(self.client.ops),{'status'})
