#!/usr/bin/env python3
"""Local Engineering adapter for the qualified RK3506 AMP RAM transport.
Firmware component only; NOT the project/app loader or persistent activation.
Runs on the isolated engineering PC. Existing staging/manifest owner is upstream.
"""
import argparse
from contextlib import redirect_stdout
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import types
import time
from uuid import UUID

from vclp_rk3506_transport import RamTransport, Receipt, TftpServer

HERE = Path(__file__).resolve().parent
CLI_PIN = 'f0e976cc8d7b7dbf0ac153ae34f9e02ab21b6409ef30aa30dc036ec5696ea266'
DIAG = struct.Struct('>10IQ')
RAW = struct.Struct('<IIIBBBBBBHI')
DLC_LENGTH = (0,1,2,3,4,5,6,7,8,12,16,20,24,32,48,64)

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def load(tools=HERE):
    path = Path(tools)/'vclp_r02b.py'
    raw = path.read_bytes()
    check(sha(raw)==CLI_PIN, 'Pinned management CLI mismatch')
    mod = types.ModuleType('rk3506_legacy_transport')
    mod.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), mod.__dict__)
    return mod, mod.load()

def validate_firmware(base, path, digest):
    """Verify already staged component bytes, not a whole deployment manifest."""
    check(isinstance(digest,str) and len(digest)==64 and all(c in '0123456789abcdef' for c in digest), 'Canonical raw SHA256 required')
    raw = base.read_bounded(Path(path))
    check(sha(raw)==digest, 'Staged component hash mismatch')
    with redirect_stdout(sys.stderr):
        payload = base.source_payloads(raw)
    check(b'VCLPMG02' in payload[0] and b'[R02B-READY]' in payload[0], 'Only compatible management AMP firmware admitted; not Host ELF or user app')
    fit = base.canonical(payload)
    return {'scope':'AMP_FIRMWARE_RAM_ONLY', 'component_sha256':digest,
            'fit_sha256':sha(fit), 'bytes':len(raw), 'canonical_bytes':len(fit),
            'core_bytes':[len(p) for p in payload], 'boot_abi':1,'layout':1,
            'project_activation_available':False},raw

def decode_can(body,rc,after,role):
    check(len(body)>=DIAG.size and rc in (0,1,2,3),'Invalid CAN response')
    oldest,latest,c0,c1,invalid,e0,e1,live,s0,s1,ticks=DIAG.unpack_from(body)
    check(oldest==max(1,latest-127) and c0+c1==latest and live<=3,'Inconsistent CAN snapshot')
    check(after<=latest and rc!=3,'Stale/invalid CAN cursor')
    result={'oldest':oldest,'latest':latest,'counts':[c0,c1], 'invalid':invalid,
            'errors':[e0,e1],'sticky_irq':[s0,s1],'live_mask':live,'frame':None,'gap':0}
    if rc==1:
        check(after==latest and len(body)==DIAG.size and ticks==0,'Invalid empty CAN reply')
        return result
    check(len(body)>=DIAG.size+RAW.size,'Short CAN raw record')
    seq,delta,ident,bus,dlc,length,flags,quality,err,reserved,txid=RAW.unpack_from(body,DIAG.size)
    check(0<=dlc<=15 and flags&~23==0 and quality==1 and not (err or reserved or txid or delta),'Unsupported CAN raw metadata')
    check(bus in (2*(role-1),2*(role-1)+1) and ident<= (0x1fffffff if flags&1 else 0x7ff),'Incorrect CAN source/ID')
    fd=bool(flags&2);rtr=bool(flags&16)
    check((fd and not rtr) or (not fd and dlc<=8 and not flags&4),'Invalid CAN frame format')
    check(length==(0 if rtr else DLC_LENGTH[dlc]),'CAN DLC/payload mismatch')
    payload=body[DIAG.size+RAW.size:]
    check(len(payload)==((length+3)&~3) and not any(payload[length:]),'CAN payload padding mismatch')
    want=max(after+1,oldest)
    check(seq==want and seq<=latest and rc==(2 if want>after+1 else 0),'CAN sequence/gap mismatch')
    ns=ticks*125//3 # 24 MHz generic counter, local FIFO-service approximation
    result['gap']=want-after-1
    result['frame']={'sequence':seq,'bus':bus,'identifier':ident,'direction':'RX','dlc':dlc,'length':length,
        'payload':payload[:length].hex(),'fd':fd,'brs':bool(flags&4),'esi':None,'ide':bool(flags&1),
        'rtr':rtr,'source_ns':ns,'rx_ns':ns,'timestamp_quality':'LOCAL_FIFO_SERVICE_APPROX','quality':quality}
    return result

class Link:
    def __init__(self,target,registry,tools=HERE,timeout=.7):
        self.tools=Path(tools).resolve();self.registry=Path(registry).resolve()
        self.cli,self.base=load(self.tools)
        self.client=self.cli.Client(types.SimpleNamespace(registry=self.registry,timeout=timeout),self.base,target)
        self.target=target
    def describe(self):
        status, boot = self.client.status()
        return {'scope':'RK3506_AMP_BENCH','firmware_ram_upload':True,'project_activation':False,
                'cid_sha256':self.client.cid.hex(), 'target':self.client.target,
                'boot':{'transaction':boot[0].hex(),'boot_epoch':boot[1]},
                'healthy':self.client.healthy(status), 'status':status}
    def probe(self):
        first = self.describe()
        boot = (bytes.fromhex(first['boot']['transaction']), first['boot']['boot_epoch'])
        time.sleep(.3)
        second, current = self.client.status(boot)
        check(current == boot and self.client.healthy(second) and first['healthy'] and
              second['fit_sha256'] == first['status']['fit_sha256'] and
              all(second['hb'+str(i)] != first['status']['hb'+str(i)] for i in range(3)),
              'Read-only target liveness verification failed')
        return first | {'status':second, 'heartbeats_progressing':True,
                        'project_generation':None, 'project_generation_available':False}
    def validate(self,image,digest):
        return validate_firmware(self.base,image,digest)[0]
    def _transport(self):
        return RamTransport(self.client, self.base, server_factory=lambda wire, wait:
                            TftpServer(self.tools, self.registry, self.target, wire, wait))
    def activate_ram(self,image,digest,expected_fit,*,transaction,receipt,wait=120,runtime_wait=120,expected_boot=None):
        evidence,raw=validate_firmware(self.base,image,digest)
        with redirect_stdout(sys.stderr):
            fit=self.base.canonical(self.base.source_payloads(raw))
        check(sha(fit)==evidence['fit_sha256'],'Canonical FIT changed')
        result=self._transport().activate(transaction=transaction,fit=fit,component_sha256=digest,
                                          expected_fit=expected_fit,receipt=Receipt(receipt),
                                          wait=wait,runtime_wait=runtime_wait,expected_boot=expected_boot)
        return evidence | result
    def reconcile_ram(self,*,transaction,receipt,runtime_wait=120):
        return self._transport().reconcile(transaction=transaction,receipt=Receipt(receipt),
                                           runtime_wait=runtime_wait)
    def can_read(self,after=0,limit=8,expected_boot=None,*,expected_fit=None):
        check(type(after) is int and 0<=after<=0xffffffff and type(limit) is int and 1<=limit<=64,'Invalid CAN cursor/limit')
        status,boot=self.client.status()
        identity={'transaction':boot[0].hex(),'boot_epoch':boot[1]}
        check(expected_boot is None or expected_boot==identity,'CAN boot changed; reset observation cursor')
        check(after==0 or expected_boot is not None,'Nonzero cursor requires prior boot identity')
        check(self.client.healthy(status),'Target management unavailable')
        check(expected_fit is None or (status['fit_sha256']==expected_fit and status['source']==1),
              'CAN RAM firmware identity mismatch')
        rows=[];gap=0;cursor=after
        for _ in range(limit):
            rc,_,_,_,body=self.client.request(5,boot,arg=cursor)
            x=decode_can(body,rc,cursor,self.client.role)
            gap+=x['gap']
            if x['frame'] is None:break
            rows.append(x['frame']);cursor=x['frame']['sequence']
        final,final_boot=self.client.status(boot)
        check(final_boot==boot and self.client.healthy(final) and final['fit_sha256']==status['fit_sha256'],
              'CAN readback boot, firmware or health changed')
        counts=[0]*4;start=2*(self.client.role-1);counts[start:start+2]=x['counts']
        return {'scope':'PHYSICAL_CAN_DIAGNOSTIC_TAP','boot':identity,'cursor':cursor,'frames':rows,
                'overwritten_before_filter':gap,'observed_bus_counts':counts,'bus_load':None,
                'diagnostics':{k:x[k] for k in ('oldest','latest','invalid','errors','sticky_irq','live_mask')}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--registry',type=Path,default=Path('C:/VCLP-Hardware/SN00/identity.json'))
    p.add_argument('--tools',type=Path,default=HERE)
    sub=p.add_subparsers(dest='command',required=True)
    for name in ('describe','validate','activate-ram','reconcile-ram','can-read'):
        q=sub.add_parser(name);q.add_argument('target',choices=('RT-A','RT-B'))
        if name in ('validate','activate-ram'):
            q.add_argument('--image',type=Path,required=True);q.add_argument('--sha256',required=True)
        if name=='activate-ram':q.add_argument('--expected-fit',required=True);q.add_argument('--confirm',action='store_true')
        if name in ('activate-ram','reconcile-ram'):
            q.add_argument('--transaction',type=UUID,required=True);q.add_argument('--receipt',type=Path,required=True)
        if name=='can-read':q.add_argument('--after',type=int,default=0);q.add_argument('--limit',type=int,default=8);q.add_argument('--boot-json',type=json.loads)
    a=p.parse_args();link=Link(a.target,a.registry,a.tools)
    if a.command=='describe':r=link.describe()
    elif a.command=='validate':r=link.validate(a.image,a.sha256)
    elif a.command=='activate-ram':
        check(a.confirm,'Explicit --confirm required');r=link.activate_ram(a.image,a.sha256,a.expected_fit,transaction=a.transaction,receipt=a.receipt)
    elif a.command=='reconcile-ram':r=link.reconcile_ram(transaction=a.transaction,receipt=a.receipt)
    else:r=link.can_read(a.after,a.limit,a.boot_json)
    print(json.dumps(r,indent=2))
    if r.get('state')=='IN_DOUBT':raise SystemExit(2)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,RuntimeError,TimeoutError,subprocess.CalledProcessError) as e:raise SystemExit('FAIL: '+str(e))
