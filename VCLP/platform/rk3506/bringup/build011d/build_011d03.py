"""Build-only one-shot Core1 application execution candidate. Never deploy."""
import argparse
import io
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

import build_011d02b as link
import compose_011d02b as comp
from audit_011d02b_failure import direct_routes
from rtos_allocator import SDK_ALLOCATOR_SOURCES, audit as allocator_audit, symbols

HERE=Path(__file__).resolve().parent
PREFIX='BUILD-011D-03A-EXEC'
R04='513b4a96eed9db435cbf020e1496e5ad5cf10a4501ab93d04381e83a055c95ee'


def require(ok,message):
    if not ok: raise ValueError(message)


def replace_once(raw,anchor,value):
    require(raw.count(anchor)==1,'Source anchor differs: '+repr(anchor))
    return raw.replace(anchor,value,1)


def patch_execution(raw,adapter,probe):
    require(link.sha(raw)==link.BASE_MAIN,'Exact 011C main required')
    anchor=b'static int vclp_native_main(void)\n{'
    definitions=b'#if VCLP_CORE_ID == 1\nint vclp_011d_link_probe(void) __attribute__((noinline));\n'+adapter+b'\n#endif\n'+probe+b'\n'
    raw=replace_once(raw,anchor,definitions+anchor)
    anchor=b'static void mg_run(uint32_t *count,unsigned platform_ok){'
    raw=replace_once(raw,anchor,b'static void d03_report(uint64_t now);\n'+anchor)
    anchor=b'            if(prx_live)prx_service();'
    raw=replace_once(raw,anchor,anchor+b'\n            d03_report(now);')
    anchor=b'        rt_thread_mdelay(100);\n    }\n}\n#endif\n\nint main('
    return replace_once(raw,anchor,b'#if VCLP_CORE_ID == 1\n        d03_poll();\n#endif\n'+anchor)


def install_core1_link(builder,obj,libs,out):
    original_helper=builder.helper
    events=[]
    def helper(name,expected):
        module=original_helper(name,expected)
        if name!='vclp_build006cd': return module
        original_run=module.run
        def run(cmd,cwd,env,log):
            if env.get('CUR_CPU')=='1' and cmd and str(cmd[0])=='scons' and any(str(x).startswith('-j') for x in cmd[1:]):
                path=Path(cwd)/'SConstruct'; raw=path.read_bytes()
                changed=link.patch_sconstruct(raw,obj,libs)
                (out/'SConstruct.core1').write_bytes(changed)
                with link.temporary_source(path,link.SCONSTRUCT,changed): original_run(cmd,cwd,env,log)
                events.append('core1-link-complete')
            else: original_run(cmd,cwd,env,log)
        module.run=run
        return module
    builder.helper=helper
    return events


def verify_baseline(base,archive,r04):
    raw=comp.bounded(archive,8*1024*1024)
    require(comp.sha(raw)==comp.BASE_ZIP,'Baseline archive differs')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        raw_fit=comp.read_zip(z,'candidate/amp.img',4*1024*1024)
        require(comp.sha(raw_fit)==comp.BASE_IMAGE,'Baseline raw FIT differs')
        old=comp.check_payloads(base,raw_fit,comp.BASE_CORES)
        require(comp.sha(base.canonical(old))==comp.BASE_FIT,'Baseline canonical FIT differs')
        shared={name:comp.read_zip(z,name,512*1024) for name in comp.SHARED_SOURCES}
    image=comp.bounded(r04,4*1024*1024)
    require(comp.sha(image)==R04,'Accepted R04 composition differs')
    r04_payloads=comp.check_payloads(base,image,(comp.BASE_CORES[0],comp.R03_CORES[1],comp.BASE_CORES[2]))
    require(base.canonical(r04_payloads)==image,'R04 is not canonical')
    return old,shared


def compose_execution(base,old,payloads):
    require(tuple(map(comp.sha,old))==comp.BASE_CORES,'Baseline cores differ')
    require(len(payloads)==3 and all(0<len(p)<=0x100000 for p in payloads),'Core size outside bounds')
    selected=[payloads[0],payloads[1],old[2]]
    require(selected[0]!=old[0] and selected[1]!=old[1],'Execution components not changed')
    fit=base.canonical(selected)
    require(base.source_payloads(fit)==selected and base.canonical(base.source_payloads(fit))==fit,'FIT roundtrip differs')
    return fit,selected


def build(a):
    out=a.out.resolve();out.mkdir(parents=True,exist_ok=False)
    report={'scope':'CORE1_STATIC_APPLICATION_EXECUTION_CANDIDATE','status':'FAILED',
            'target_executed':False,'activation_authorized':False,'project_activation':False,
            'physical_can_input':False,'production_ipc':False,'tls_isolation_qualified':False,
            'exception_unwind_executed':False}
    try:
        sdk=a.sdk.resolve(strict=True);tc=sdk/link.SDK_TOOLS;tools=a.tools.resolve(strict=True)
        obj=a.object.resolve(strict=True)
        require(comp.sha(comp.bounded(obj,16*1024*1024))==link.OBJECT,'Accepted ARM object differs')
        base=comp.load_fit(tools)
        old,shared=verify_baseline(base,a.baseline_review,a.r04)
        for name,pin in SDK_ALLOCATOR_SOURCES.items():
            require(comp.sha(comp.bounded(sdk/name,512*1024))==pin,'SDK allocator source differs: '+name)
        libs=[]
        for name,pin in link.LIBRARIES.items():
            p=Path(link.call([tc/'arm-none-eabi-g++',*link.ARM_FLAGS,'-print-file-name='+name]).strip()).resolve(strict=True)
            require(link.sha(p.read_bytes())==pin,'SDK library differs: '+name);libs.append(p)
        legacy=link.pinned_module(tools/'vclp_build011a_r02b_r02.py',link.LEGACY,'vclp_011d03_legacy')
        can=link.pinned_module(HERE.parent/'build011c/vclp_build011c_can.py',link.CAN_BUILDER,'vclp_011d03_can')
        legacy.PREFIX=PREFIX;builder,gate=legacy.builder(False)
        original=builder.patch
        adapter=(HERE/'rtos_link_adapter.c').read_bytes();probe=(HERE/'rtos_execution_probe.c').read_bytes()
        builder.patch=lambda raw:patch_execution(can.patch(original(raw)),adapter,probe)
        expected_main=patch_execution(shared['main.can.c'],adapter,probe)
        (out/'expected-main.c').write_bytes(expected_main)
        events=install_core1_link(builder,obj,libs,out)
        def runs():return {p.resolve() for p in gate.ROOT.glob(PREFIX+'-*') if p.is_dir() and re.fullmatch(PREFIX+r'-\d{8}-\d{6}',p.name)}
        before=runs();argv=sys.argv[:]
        try:
            sys.argv=[str(__file__),'--sdk',str(sdk),'--jobs',str(a.jobs)];builder.main()
        finally:
            sys.argv=argv;report['legacy_runs']=sorted(map(str,runs()-before))
        new=runs()-before;require(len(new)==1 and events==['core1-link-complete'],'Expected one SDK build and Core1 link')
        run=new.pop();report['legacy_evidence']=str(run)
        cand,hashes=gate.validate(run,sdk,builder,gate.helper('vclp_build006cd'),gate.helper('vclp_build006e_r02'))
        for name,raw in shared.items():
            require(comp.bounded(run/name,512*1024)==(expected_main if name=='main.can.c' else raw),'Shared source/config differs: '+name)
        payloads=[comp.bounded(cand/f'core{i}.bin',0x100000) for i in range(3)]
        require(tuple(map(comp.sha,payloads))==tuple(hashes[f'core{i}.bin'] for i in range(3)),'SDK payload differs')
        require(base.source_payloads(comp.bounded(cand/'amp.img',4*1024*1024))==payloads,'SDK FIT payload differs')
        local=Path.home()/'vclp/build'/run.name
        for i in (0,1):
            elf=local/f'core{i}/rtthread.elf'; defined=link.call([tc/'arm-none-eabi-nm','-S','--defined-only',elf]); undefined=link.call([tc/'arm-none-eabi-nm','-u',elf])
            (out/f'core{i}-symbols.txt').write_text(defined);(out/f'core{i}-undefined.txt').write_text(undefined)
            rows=symbols(defined)
            require(not any(len(p:=l.split())!=2 or p[0] not in ('w','v') for l in undefined.splitlines() if l.strip()),'Strong unresolved symbol')
            if i==0:
                require(b'[D03-RESULT]' in payloads[0] and b'[D03-REQUEST]' in payloads[0],'Management diagnostics missing')
                require('vclp_011d_static_selfcheck' not in rows,'Application linked into Core0')
            else:
                report['core1_load_segments']=comp.elf_extent(comp.bounded(elf,64*1024*1024))
                dis=link.call([tc/'arm-none-eabi-objdump','-d',elf]);(out/'core1-disasm.txt').write_text(dis)
                report.update(allocator_audit(defined,undefined,direct_routes(dis)))
                require('d03_worker' in rows and 'd03_stack' in rows and rows['d03_stack'][1]==16384,'Static task or stack missing')
                stack,size,_=rows['d03_stack']
                require(stack%16==0 and 0x03a00000<=stack<stack+size<=rows['__heap_begin'][0],'Stack extent invalid')
                worker=re.search(r'(?ms)^\s*[0-9a-f]+ <d03_worker>:\n(.*?)(?=^\s*[0-9a-f]+ <[^>]+>:$|\Z)',dis)
                require(worker and re.search(r'\bblx?\s+[0-9a-f]+\s+<vclp_011d_link_probe(?:_from_(?:arm|thumb))?>',worker[1]),'Worker-to-runtime call missing')
        fit,selected=compose_execution(base,old,payloads)
        for i,p in enumerate(selected):(out/f'core{i}.bin').write_bytes(p)
        (out/'amp.img').write_bytes(fit)
        report.update({'core_binary_sha256':{str(i):comp.sha(p) for i,p in enumerate(selected)},'core2_unchanged':selected[2]==old[2],
                       'discarded_rebuilt_core2_sha256':comp.sha(payloads[2]),'component_sha256':comp.sha(fit),'fit_sha256':comp.sha(fit),'bytes':len(fit),
                       'stack_provision_bytes':16384,'status':'EXECUTION_CANDIDATE_BUILD_PASS_NOT_EXECUTED'})
    except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError,zipfile.BadZipFile) as e:
        report['error']=str(e);raise
    finally:(out/'result.json').write_text(json.dumps(report,indent=2)+'\n')
    return report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('object','baseline-review','r04','out'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--sdk',type=Path,default=Path.home()/'vclp/sdk/Luckfox-Lyra-202610')
    p.add_argument('--tools',type=Path,default=Path('/mnt/d/VCLP/Tools'))
    p.add_argument('--jobs',type=int,default=8)
    print(json.dumps(build(p.parse_args()),indent=2))


if __name__=='__main__':main()
