#!/usr/bin/env python3
"""SN00 AMP-only integration candidate: existing R02B-R02 management + passive CAN RX."""
import hashlib, sys, types
from pathlib import Path
HERE=Path(__file__).resolve().parent
PIN='8df7e07c46ce9c62f0f27154a04ada180d82aa365e538c0a4c572b7ce76801db'
MAIN_PIN='ed5a23e72a3803e83dcde663336fe3186e3352a1c9b77bb2dcb1e88715841c2d'
def sha(b):return hashlib.sha256(b).hexdigest()
def require(ok,msg):
    if not ok:raise RuntimeError(msg)
def load():
    p=HERE/'vclp_build011a_r02b_r02.py';raw=p.read_bytes();require(sha(raw)==PIN,'R02B-R02 builder mismatch')
    m=types.ModuleType('r02b_can_base');m.__file__=str(p);exec(compile(raw,str(p),'exec'),m.__dict__);return m

def patch(raw):
    require(sha(raw)==MAIN_PIN,'unexpected R02B-R02 generated source')
    def one(a,b):
        nonlocal raw
        a=a.encode();b=b.encode();require(raw.count(a)==1,'anchor mismatch: '+str(a[:100]));raw=raw.replace(a,b,1)
    one('static int ct_setup(unsigned i)','static int ct_setup_mode(unsigned i,unsigned passive)')
    one('    rt_hw_interrupt_install(s->irq,ct_irq,s,"canloop");','    if(passive)return 1;\n    rt_hw_interrupt_install(s->irq,ct_irq,s,"canloop");')
    one('static uint32_t ct_pattern(', 'static int ct_setup(unsigned i){return ct_setup_mode(i,0);}\nstatic uint32_t ct_pattern(')
    code=(HERE/'vclp_can_ingress.c').read_text();require(sha(code.encode())==CAN_PIN,'CAN source mismatch')
    one('static unsigned mg_command(', code+'\nstatic unsigned mg_command(')
    one('p[9]>4U','p[9]>5U')
    one('    if(nb2_be(p+84))return 0;', '''    if(op==5U){
        if(mg_nonzero(p+88,16))return 0;
        unsigned rc=0,n=prx_read(nb2_be(p+84),out+MG_HEAD,&rc);out[11]=(uint8_t)rc;return MG_HEAD+n;
    }
    if(nb2_be(p+84))return 0;''')
    one('    rt_kprintf("[R02B-REBOOT] PSCI SYSTEM_RESET\\n");vclp_dsb();','    if(prx_attempted&&!prx_stop()){mg_fatal=8;mg_latched=1;return;}\n    rt_kprintf("[R02B-REBOOT] PSCI SYSTEM_RESET\\n");vclp_dsb();')
    one('            mg_maintain(ipc_counter());','''            mg_maintain(ipc_counter());
            if(mg_ready&&!prx_attempted)(void)prx_start();
            if(prx_live)prx_service();''')
    return raw

CAN_PIN='7c3863ce5f85a81093a87f72f476c9c57b76f0e28f2e8baf6f09e6ea3eecbbe9'
def main():
    m=load();old=m.patch
    m.PREFIX='BUILD-011C-CAN-RX';m.patch=lambda raw,can=False:patch(old(raw,False))
    # Prevent accidentally combining destructive bench loopback and passive RX.
    require('--can-regression' not in sys.argv,'passive profile only')
    if '--out' not in sys.argv:sys.argv.extend(['--out','/mnt/d/VCLP/Firmware/RK3506/Reference/Self-Built/202610-VCLP-Native-AMP-011C-CAN-RX/amp.img'])
    m.main()
if __name__=='__main__':main()
