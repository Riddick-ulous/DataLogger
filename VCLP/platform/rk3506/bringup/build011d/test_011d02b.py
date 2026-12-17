"""Host checks for 02B gate/adapter. No actual RTOS scheduler or newlib."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import build_011d02b as gate

HERE = Path(__file__).resolve().parent


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


class LinkGateTests(unittest.TestCase):
    def test_patch_preserves_main_and_core_scope(self):
        raw = b'prefix\nstatic int vclp_native_main(void)\n{\nreturn 0;\n}'
        adapter = b'int vclp_011d_link_probe(void){return 0;}'
        with patch.object(gate,'BASE_MAIN',digest(raw)):
            updated = gate.patch_main(raw,adapter)
            self.assertEqual(updated, raw+b'\n#if defined(VCLP_NATIVE_AMP) && VCLP_CORE_ID == 1\n'+adapter+b'\n#endif\n')
            self.assertEqual(updated.count(b'vclp_011d_link_probe'),1)
            with self.assertRaises(ValueError):
                gate.patch_main(updated,adapter)

    def test_scons_object_and_group_after_source_list(self):
        raw = b'DoBuilding(TARGET, objs)\n'
        class Env(dict):
            def File(self,p): return p
        env = Env(LINKCOM='$LINK $SOURCES $_LIBFLAGS')
        calls = []
        scope = {'env':env,'TARGET':'rtthread.elf','objs':['baseline.o'],
                 'DoBuilding':lambda target,objects:calls.append((target,objects))}
        with patch.object(gate,'SCONSTRUCT',digest(raw)):
            code = gate.patch_sconstruct(raw,Path('/x/runtime.o'),[Path('/x/libstdc++.a'),Path('/x/libc.a')])
            exec(compile(code,'SConstruct','exec'),scope)
            self.assertEqual(calls,[('rtthread.elf',['baseline.o','/x/runtime.o'])])
            self.assertTrue(env['LINKCOM'].endswith('-Wl,--start-group /x/libstdc++.a /x/libc.a -Wl,--end-group'))
            self.assertIn('-Wl,-u,vclp_011d_link_probe',env['LINKCOM'])
            self.assertIn('-Wl,--wrap=_sbrk_r',env['LINKCOM'])
            env['LINKCOM']='unexpected'
            with self.assertRaises(RuntimeError): exec(code,scope)

    def test_actual_linker_wrap_keeps_vendor_definition_separate(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            (p/'caller.c').write_text('extern int sdk_call(void); int main(void){return sdk_call()!=42;}')
            (p/'vendor.c').write_text('int sdk_call(void){return -1;}')
            (p/'adapter.c').write_text('int __wrap_sdk_call(void){return 42;}')
            subprocess.run(['gcc',*(str(p/n) for n in ('caller.c','vendor.c','adapter.c')),
                            '-Wl,--wrap=sdk_call','-o',str(p/'run')],check=True)
            subprocess.run([str(p/'run')],check=True)

    def test_sdk_source_restore_even_on_failure(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'SConstruct'; raw=b'baseline'; p.write_bytes(raw)
            with self.assertRaises(RuntimeError):
                with gate.temporary_source(p,digest(raw),b'temporary'):
                    self.assertEqual(p.read_bytes(),b'temporary')
                    raise RuntimeError('link failed')
            self.assertEqual(p.read_bytes(),raw)
            with self.assertRaises(ValueError):
                with gate.temporary_source(p,'0'*64,b'bad'):
                    self.fail('unexpected source edited')
            self.assertEqual(p.read_bytes(),raw)

    def test_hook_only_core1_build(self):
        import types
        raw=b'DoBuilding(TARGET, objs)\n'
        with tempfile.TemporaryDirectory() as td:
            p=Path(td); source=p/'SConstruct';source.write_bytes(raw)
            main = p/'applications/main.c'; main.parent.mkdir()
            baseline = b'static int vclp_native_main(void)\n{\nreturn 0;\n}\n'
            main.write_bytes(baseline)
            adapter = b'int vclp_011d_link_probe(void){return 0;}'
            snapshots=[]; mains=[]
            def run(cmd,cwd,env,log):
                snapshots.append(source.read_bytes()); mains.append(main.read_bytes())
            module=types.SimpleNamespace(run=run)
            builder=types.SimpleNamespace(helper=lambda *_:module)
            with patch.object(gate,'SCONSTRUCT',digest(raw)), patch.object(gate,'BASE_MAIN',digest(baseline)):
                events=gate.install_link_hook(builder,Path('/runtime.o'),[Path('/lib.a')],p,adapter)
                wrapped=builder.helper('vclp_build006cd','pin')
                for core,cmd in ((0,['scons','-j8']),(1,['scons','-c']),(1,['scons','-j8']),(2,['scons','-j8'])):
                    wrapped.run(cmd,p,{'CUR_CPU':str(core)},p/'log')
            self.assertEqual(events,['core1-link-complete'])
            self.assertEqual(snapshots[:2],[raw,raw])
            self.assertNotEqual(snapshots[2],raw)
            self.assertEqual(snapshots[3],raw)
            self.assertEqual(source.read_bytes(),raw)
            self.assertEqual(mains[:2], [baseline,baseline])
            self.assertTrue(mains[2].startswith(baseline))
            self.assertIn(adapter,mains[2])
            self.assertEqual(mains[3],baseline)
            self.assertEqual(main.read_bytes(),baseline)
            self.assertEqual((p/'main.core1.c').read_bytes(),mains[2])

    @staticmethod
    def symbols():
        names=('vclp_011d_link_probe','vclp_011d_static_selfcheck','vclp_get_app_v1','vclp_get_api_v1','__wrap__sbrk_r')
        return '\n'.join([f'03a001{i}0 00000010 T {n}' for i,n in enumerate(names)]+[
            '03a20000 00010000 b vclp_cpp_heap','03a38000 B __heap_begin',
            '03b00000 B __heap_end','03a10000 R __exidx_start','03a11000 R __exidx_end'])

    def test_final_link_budget_and_weak_symbols(self):
        symbols=self.symbols()
        report=gate.audit_symbols(symbols,'         w _ITM_RU1\n')
        self.assertEqual(report['cpp_heap_bytes'],65536)
        self.assertEqual(report['rtos_heap_bytes'],0xc8000)
        self.assertEqual(report['undefined_weak'],['_ITM_RU1'])
        for changed in (symbols.replace('00010000 b','00020000 b'),
                        symbols.replace('03a38000 B','03ae0000 B'),
                        symbols.replace('03a11000 R','03a11001 R'),
                        symbols.replace('vclp_get_app_v1','wrong')):
            with self.assertRaises(ValueError): gate.audit_symbols(changed,'')
        with self.assertRaises(ValueError): gate.audit_symbols(symbols,' U _sbrk\n')

    def test_adapter_with_host_rtos_stubs(self):
        # Compile and execute the exact adapter body, with explicit fake
        # RTOS identity and reentrancy only. This is not a newlib malloc test.
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            (p/'reent.h').write_text('#include <sys/types.h>\ntypedef off_t _off_t; typedef ssize_t _ssize_t; struct _reent {int _errno;};\n')
            (p/'rtthread.h').write_text('typedef void *rt_thread_t; typedef long rt_base_t; rt_thread_t rt_thread_self(void); unsigned rt_interrupt_get_nest(void); rt_base_t rt_hw_interrupt_disable(void); void rt_hw_interrupt_enable(rt_base_t);\n')
            (p/'test.c').write_text(r'''
#include <assert.h>
#include <stdint.h>
#include "rtos_link_adapter.c"
static int a,b;
static void *thread=&a;
static unsigned irq;
static rt_base_t masked;
static int ran;
rt_thread_t rt_thread_self(void){return thread;}
unsigned rt_interrupt_get_nest(void){return irq;}
rt_base_t rt_hw_interrupt_disable(void){rt_base_t old=masked; masked=1;return old;}
void rt_hw_interrupt_enable(rt_base_t old){masked=old;}
int vclp_011d_static_selfcheck(void){assert(!masked);ran++;return 7;}
int main(void){
    struct _reent r={0};
    assert(__wrap__sbrk_r(&r,0)==(void*)-1 && r._errno==EPERM);
    irq=1; assert(vclp_011d_link_probe()==-1); irq=0;
    thread=0; assert(vclp_011d_link_probe()==-1); thread=&a;
    assert(vclp_011d_link_probe()==7 && ran==1);
    assert(vclp_011d_link_probe()==-1 && ran==1 && !masked);
    assert(((uintptr_t)vclp_cpp_heap%16)==0);
    assert(__wrap__sbrk_r(&r,0)==vclp_cpp_heap);
    assert(__wrap__sbrk_r(&r,32)==vclp_cpp_heap);
    assert(__wrap__sbrk_r(&r,-16)==vclp_cpp_heap+32);
    assert(__wrap__sbrk_r(&r,PTRDIFF_MIN)==(void*)-1 && r._errno==ENOMEM);
    assert(__wrap__sbrk_r(&r,PTRDIFF_MAX)==(void*)-1 && r._errno==ENOMEM);
    assert(__wrap__sbrk_r(&r,-17)==(void*)-1 && r._errno==ENOMEM);
    assert(__wrap__sbrk_r(&r,VCLP_CPP_HEAP_BYTES-16)==vclp_cpp_heap+16);
    assert(__wrap__sbrk_r(&r,1)==(void*)-1 && r._errno==ENOMEM);
    thread=&b; assert(__wrap__sbrk_r(&r,-16)==(void*)-1 && r._errno==EPERM);
    thread=&a; irq=1; assert(__wrap__sbrk_r(&r,-16)==(void*)-1 && r._errno==EPERM); irq=0;
    assert(__wrap__sbrk_r(&r,-(ptrdiff_t)VCLP_CPP_HEAP_BYTES)==vclp_cpp_heap+VCLP_CPP_HEAP_BYTES);
    assert(__wrap__sbrk_r(&r,-1)==(void*)-1 && r._errno==ENOMEM);
    assert(__wrap__sbrk_r(&r,0)==vclp_cpp_heap);
    char c='x'; struct stat st;
    assert(__wrap__read_r(&r,0,&c,1)==-1 && c=='x' && r._errno==EBADF);
    assert(__wrap__write_r(&r,1,&c,1)==-1 && r._errno==EBADF);
    assert(__wrap__lseek_r(&r,1,0,0)==-1 && r._errno==EBADF);
    assert(__wrap__fstat_r(&r,1,&st)==-1 && r._errno==EBADF);
    assert(__wrap__isatty_r(&r,1)==0 && r._errno==EBADF);
    assert(__wrap__close_r(&r,1)==-1 && r._errno==EBADF);
    return 0;
}
''')
            subprocess.run(['gcc','-std=c11','-O2','-Wall','-Wextra','-Werror','-fsanitize=undefined',
                            '-I'+str(p),'-I'+str(HERE),str(p/'test.c'),'-o',str(p/'test')],check=True)
            subprocess.run([str(p/'test')],check=True)


if __name__ == '__main__':
    unittest.main()
