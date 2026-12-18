"""Compose accepted 011C Core0/2 with exact 011D R03 Core1, offline only.

Reuses the existing canonical FIT serializer/parser; no new SDK build,
no deployment, no change to the original evidence or firmware directories.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import zipfile

from build_011d02b import pinned_module, BASE_OTHER, SDK_TOOLS
from audit_011d02b_failure import direct_routes
from rtos_allocator import audit, SDK_ALLOCATOR_SOURCES

BASE_ZIP = '83158d119d140dc226e0016ac631b57cd227994d9d9289edfce02afb5a0e77e5'
BASE_IMAGE = '11116480c8d620dc2efda2c1652a9fa6cfa17274586feb100cfc7b9eabf823e0'
BASE_FIT = '90c3b8f2c9803fe649776403c9df647da47d20540766dfac03baeedb2abc5fe8'
BASE_CORES = (BASE_OTHER[0], 'a77adee65acbb7fa79dabf0b125457c3b583dcebce1cac4254e100a63a9edd17', BASE_OTHER[2])
R03_RUN = 'BUILD-011D-02B-R03-LINK-20261217-234327'
R03_CORES = ('e6d65712eac97b1e77f7f806a122ae0fe653ed5f9c8a8a594ab500fead382b23',
             '48c8a1c8d815a2d65d1b49b8741521dd1d22c16ca60f6392483f80ae18beaeb9',
             '27bc42fdaa5a794331caf5c081943964502d4a7d56cb34a1343f46eb9036ff5c')
R03_ELF = '286ebf53811ec05a8d5c6ce6f215cbe978854f95c87423f1bddb8d043cbf4a9a'
PINS = {
    'vclp_011a_r02a_stage_fix.py':'efb8b8bf3672c9b8553f6fbf688b935c469db6084904c65062965e8cb5974b2f',
    'vclp_build011a_r02a.py':'e157b308d337b2ab2f44319cfddfd52025417f434fd304db165420ae498012c5',
    'vclp_build011a_boot_audit.py':'292d4a84c5246d53b2cb3841016f75f355739f302ec8f8c1f3e779290e5b9246',
}
SHARED_SOURCES = ('main.can.c','board.can.c','hal_gic.c.can','interrupt.c.can','trap.c.can',
                  'core0/rtconfig.h','core1/rtconfig.h','core2/rtconfig.h','candidate/vclp-native.its')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def bounded(path, limit):
    with Path(path).open('rb') as f:
        raw = f.read(limit+1)
    require(0 < len(raw) <= limit, 'File outside bounds: '+str(path))
    return raw


def load_fit(tools):
    for name,pin in PINS.items():
        require(sha(bounded(tools/name, 512*1024)) == pin, 'FIT helper differs: '+name)
    name = 'vclp_011a_r02a_stage_fix.py'
    return pinned_module(tools/name,PINS[name],'vclp_011d_compose_fit').load()


def read_zip(z,name,limit):
    info = z.getinfo(name)
    require(0 < info.file_size <= limit, 'Archive entry outside bounds: '+name)
    return z.read(info)


def check_payloads(base, raw, expected):
    payload = base.source_payloads(raw)
    require(tuple(map(sha,payload)) == expected, 'FIT payload identities differ')
    return payload


def compose(base, old, r03):
    require(tuple(map(sha,old)) == BASE_CORES, 'Original payloads differ')
    require(tuple(map(sha,r03)) == R03_CORES, 'R03 payloads differ')
    selected = [old[0], r03[1], old[2]]
    expected = (BASE_CORES[0], R03_CORES[1], BASE_CORES[2])
    fit = base.canonical(selected)
    require(check_payloads(base,fit,expected) == selected, 'FIT round trip differs')
    require(base.canonical(base.source_payloads(fit)) == fit, 'FIT is not canonical')
    return fit, selected


def elf_extent(raw):
    require(raw[:7] == b'\x7fELF\x01\x01\x01' and len(raw)>=52, 'Expected ELF32 little endian')
    kind,machine,version,entry,phoff,_,flags,ehsize,phsize,phnum,*_ = struct.unpack_from('<HHIIIIIHHHHHH',raw,16)
    require(kind==2 and machine==40 and version==1 and entry==0x03a00000 and
            flags&0xff000000==0x05000000 and flags&0x400 and ehsize==52 and
            phsize==32 and 0<phnum<=32 and phoff+phnum*phsize<=len(raw), 'Core1 ELF header invalid')
    segments=[]
    for i in range(phnum):
        typ,off,vaddr,paddr,filesz,memsz,pflags,align=struct.unpack_from('<8I',raw,phoff+i*phsize)
        if typ!=1:
            continue
        require(vaddr==paddr and 0x03a00000<=paddr<paddr+memsz<=0x03b00000 and
                filesz<=memsz and off+filesz<=len(raw), 'Core1 PT_LOAD outside private region')
        segments.append({'base':hex(paddr),'file_bytes':filesz,'memory_bytes':memsz,'flags':pflags})
    require(segments and any(s['base']=='0x3a00000' and s['file_bytes']>0 and s['flags']&1 for s in segments), 'No executable Core1 entry segment')
    return segments


def call(cmd):
    return subprocess.check_output([str(x) for x in cmd],text=True,timeout=180)


def build(a):
    out=a.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    result={'scope':'EXACT_COMPONENT_COMPOSITION_BUILD_ONLY','status':'FAILED',
            'target_executed':False,'runtime_entry_called':False,'activation_authorized':False,
            'project_activation':False,'tls_qualified':False,'exception_runtime_qualified':False}
    try:
        base=load_fit(a.tools.resolve(strict=True))
        run=a.run.resolve(strict=True)
        require(run.name==R03_RUN,'Expected exact R03 evidence run')
        archive=bounded(a.baseline_review,8*1024*1024)
        require(sha(archive)==BASE_ZIP,'Baseline review archive differs')
        # No extraction of untrusted archive paths.
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            require(len(z.namelist())==len(set(z.namelist())), 'Duplicate archive entry')
            raw=read_zip(z,'candidate/amp.img',4*1024*1024)
            require(sha(raw)==BASE_IMAGE,'Baseline raw FIT differs')
            old=check_payloads(base,raw,BASE_CORES)
            require(sha(base.canonical(old))==BASE_FIT,'Baseline canonical FIT differs')
            for i,payload in enumerate(old):
                require(read_zip(z,f'candidate/core{i}.bin',0x100000)==payload,'Archived baseline core differs')
            shared={}
            for name in SHARED_SOURCES:
                expected=read_zip(z,name,512*1024)
                actual=bounded(run/name,512*1024)
                require(actual==expected,'Baseline shared source/config differs: '+name)
                shared[name]=sha(actual)
        result['shared_source_config_sha256']=shared
        raw=bounded(run/'candidate/amp.img',4*1024*1024)
        r03=check_payloads(base,raw,R03_CORES)
        for i,payload in enumerate(r03):
            require(bounded(run/'candidate'/f'core{i}.bin',0x100000)==payload,'R03 archived core differs')
        local=(a.local_build or Path.home()/'vclp/build'/run.name).resolve(strict=True)
        elf=local/'core1/rtthread.elf'
        elf_raw=bounded(elf,64*1024*1024)
        require(sha(elf_raw)==R03_ELF,'R03 Core1 ELF differs')
        result['core1_load_segments']=elf_extent(elf_raw)
        tc=a.sdk.resolve(strict=True)/SDK_TOOLS
        nm,objdump,objcopy=(tc/('arm-none-eabi-'+name) for name in ('nm','objdump','objcopy'))
        for name,pin in SDK_ALLOCATOR_SOURCES.items():
            require(sha(bounded(a.sdk/name,512*1024))==pin,'SDK allocator source differs: '+name)
        with tempfile.TemporaryDirectory() as td:
            rebuilt=Path(td)/'core1.bin'
            subprocess.run([str(objcopy),'-O','binary',str(elf),str(rebuilt)],check=True,timeout=180)
            require(bounded(rebuilt,0x100000)==r03[1],'R03 ELF/BIN mismatch')
        defined=call([nm,'-S','--defined-only',elf]); undefined=call([nm,'-u',elf])
        routes=direct_routes(call([objdump,'-d',elf]))
        result.update(audit(defined,undefined,routes))
        (out/'core1-symbols.txt').write_text(defined)
        (out/'core1-undefined.txt').write_text(undefined)
        fit, selected=compose(base,old,r03)
        result.update({'baseline_review_sha256':BASE_ZIP,'baseline_canonical_fit_sha256':BASE_FIT,
                       'r03_source_fit_sha256':sha(raw),'core1_elf_sha256':R03_ELF,
                       'core_binary_sha256':{str(i):sha(p) for i,p in enumerate(selected)},
                       'other_core_binary_identity':{str(i):selected[i]==old[i] for i in (0,2)},
                       'rebuilt_other_cores_rejected':{str(i):sha(r03[i]) for i in (0,2)},
                       'component_sha256':sha(fit),'fit_sha256':sha(fit),'bytes':len(fit)})
        for i,payload in enumerate(selected):
            (out/f'core{i}.bin').write_bytes(payload)
        (out/'amp.img').write_bytes(fit)
        require(bounded(out/'amp.img',4*1024*1024)==fit,'Written FIT differs')
        result['status']='FINAL_LINK_COMPOSITION_PASS_NOT_EXECUTED'
    except (OSError,ValueError,RuntimeError,KeyError,subprocess.SubprocessError,zipfile.BadZipFile) as e:
        result['error']=str(e)
        raise
    finally:
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--baseline-review',required=True,type=Path)
    p.add_argument('--run',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--local-build',type=Path)
    p.add_argument('--tools',type=Path,default=Path('/mnt/d/VCLP/Tools'))
    p.add_argument('--sdk',type=Path,default=Path.home()/'vclp/sdk/Luckfox-Lyra-202610')
    print(json.dumps(build(p.parse_args()),indent=2))


if __name__=='__main__':
    main()
