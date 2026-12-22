import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import build_011d03 as gate
import compose_011d02b as comp

HERE=Path(__file__).resolve().parent

class ExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=Path(os.environ['VCLP_011C_BASELINE_REVIEW'])
        if comp.sha(path.read_bytes())!=comp.BASE_ZIP: raise ValueError('Baseline mismatch')
        with zipfile.ZipFile(path) as z:
            cls.main=z.read('main.can.c')
            cls.base=comp.load_fit(Path(os.environ['VCLP_RK3506_TOOLS']))
            cls.old=comp.check_payloads(cls.base,z.read('candidate/amp.img'),comp.BASE_CORES)
        cls.adapter=(HERE/'rtos_link_adapter.c').read_bytes()
        cls.probe=(HERE/'rtos_execution_probe.c').read_bytes()
    def test_patch_exact_main(self):
        raw=gate.patch_execution(self.main,self.adapter,self.probe)
        self.assertIn(self.probe,raw)
        self.assertEqual(raw.count(b'd03_report(now);'),1)
        self.assertEqual(raw.count(b'd03_poll();'),1)
        self.assertIn(b'if(mg_role)mg_run(&count,platform_ok);',raw)
        with self.assertRaises(ValueError):gate.patch_execution(raw,self.adapter,self.probe)
    def test_compose_exact_core2(self):
        fit,selected=gate.compose_execution(self.base,self.old,[b'new0',b'new1',b'new2'])
        self.assertEqual(selected,[b'new0',b'new1',self.old[2]])
        self.assertEqual(self.base.source_payloads(fit),selected)
        with self.assertRaises(ValueError):gate.compose_execution(self.base,self.old,self.old)
    def test_core1_task(self):
        pre=r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#define VCLP_CORE_ID 1
#define RT_NULL ((void*)0)
#define RT_EOK 0
static uint8_t shared[0x2000] __attribute__((aligned(16)));
#define VCLP_SHARED_BASE ((uintptr_t)shared)
struct rt_thread { void (*entry)(void*); };
struct sg {unsigned reserved;}; static struct sg SG_RESULTS[3];
typedef size_t rt_size_t;
static struct rt_thread *self;
static unsigned irq, start_count, init_count, run_count, fail_init, fail_start, rc;
static void vclp_dmb(void){} static void vclp_dsb(void){}
static struct rt_thread *rt_thread_self(void){return self;}
static unsigned rt_interrupt_get_nest(void){return irq;}
static int rt_thread_init(struct rt_thread*t,const char*n,void(*fn)(void*),void*p,void*s,size_t size,int prio,int tick){
(void)n;(void)p;assert(((uintptr_t)s%16)==0 && size==16384 && prio==12 && tick==5); t->entry=fn;init_count++;return fail_init?-1:0;}
static int rt_thread_startup(struct rt_thread*t){start_count++;if(fail_start)return -1;self=t;t->entry(0);self=0;return 0;}
static uint64_t ipc_counter(void){static uint64_t t;t+=120;return t;}
static void rt_memory_info(size_t*t,size_t*u,size_t*m){*t=800000;*u=run_count?2000:1000;*m=3000;}
static int vclp_011d_link_probe(void){run_count++;return rc;}
'''
        post=r'''
#include <stdlib.h>
int main(int argc,char**argv){
    assert(argc==2);unsigned mode=(unsigned)atoi(argv[1]);
    d03_poll();assert(!init_count);
    D03->request=D03_REQUEST;d03_poll();assert(!init_count);
    SG_RESULTS[0].reserved=SG_RESULTS[1].reserved=2;
    fail_init=mode==1;fail_start=mode==2;rc=mode==3?7:0;
    d03_poll();d03_poll();assert(init_count==1);
    if(mode==1){assert(D03->phase==D03_FAIL && D03->result==0x1001 && !start_count && !run_count);}
    else if(mode==2){assert(D03->phase==D03_FAIL && D03->result==0x1002 && start_count==1 && !run_count);}
    else {assert(start_count==1 && run_count==1);assert(D03->result==rc && D03->phase==(mode==3?D03_FAIL:D03_PASS));
        assert(D03->heap_before==1000 && D03->heap_after==2000 && D03->heap_peak==3000 && D03->elapsed_ticks==120);}
    return 0;
}
'''
        self.compile_run(pre,post,('0','1','2','3'))
    def test_core0_request(self):
        pre=r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#define VCLP_CORE_ID 0
static uint8_t shared[0x2000] __attribute__((aligned(16)));
#define VCLP_SHARED_BASE ((uintptr_t)shared)
struct sg {unsigned reserved;};static struct sg SG_RESULTS[3];
static unsigned mg_ready,mg_role,mg_reboot,mg_fatal,prx_live,healthy,source,logs;
static uint8_t mg_ho[128];
static unsigned nb2_be(const uint8_t*p){(void)p;return source;}
static unsigned mg_health(uint32_t*h,uint32_t*e){(void)h;(void)e;return healthy;}
static void vclp_dmb(void){} static void vclp_dsb(void){}
static void rt_kprintf(const char*f,...){(void)f;logs++;}
'''
        post=r'''
int main(void){
    d03_report(0);assert(!D03->request);
    mg_ready=1;mg_role=1;source=0;healthy=7;prx_live=3;SG_RESULTS[1].reserved=2;
    d03_report(1);assert(!D03->request);
    source=1;healthy=3;d03_report(2);assert(!D03->request);
    healthy=7;d03_report(3);assert(D03->request==D03_REQUEST && logs==2);
    d03_report(4);assert(logs==2);
    D03->phase=D03_PASS;d03_report(5);assert(logs==4);
    d03_report(6);assert(logs==4);
    d03_report(120000005);assert(logs==6);
    mg_reboot=1;d03_report(240000005);assert(logs==6);
    return 0;
}
'''
        self.compile_run(pre,post,('',))
    def compile_run(self,pre,post,modes):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td);(d/'test.c').write_text(pre+self.probe.decode()+post)
            subprocess.run(['gcc','-std=c11','-O2','-Wall','-Wextra','-Werror','-fsanitize=undefined',str(d/'test.c'),'-o',str(d/'test')],check=True)
            for mode in modes:subprocess.run([str(d/'test'),*([mode] if mode else [])],check=True)

if __name__=='__main__':unittest.main()
