"""Offline SDK link-dependency gate for the actual 011D ARM relocatable.

No RTOS source/config changes. No syscall stubs or target operations.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

from build_011d01 import ARM_FLAGS, SDK_TOOLS


def run(cmd, log):
    cmd = [str(x) for x in cmd]
    result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, errors='replace', timeout=180)
    with log.open('a', encoding='utf-8') as f:
        f.write(repr(cmd)+'\n'+result.stdout+'\n')
    result.check_returncode()
    return result.stdout


def unresolved(nm, obj, log):
    return sorted({line.split()[-1] for line in run([nm, '-u', obj], log).splitlines()
                   if len(line.split()) >= 2 and line.split()[-2] in ('U', 'w', 'v')})


def defined_symbols(text):
    # Ignore local symbols: their spelling is not evidence of link visibility.
    return {p[-1] for line in text.splitlines() if len(p := line.split()) >= 3
            and p[-2] in ('T', 'D', 'B', 'R', 'W', 'V', 'A', 'S', 'G', 'C')}


def archive_link(cxx, flags, obj, libraries, out, log):
    linked = out/'sdk-resolved.o'
    run([cxx, *flags, '-r', '-nostdlib', '-Wl,-Map='+str(out/'sdk-link.map'),
         obj, '-Wl,--start-group', *libraries, '-Wl,--end-group', '-o', linked], log)
    return linked


def audit(a):
    obj = a.object.resolve(strict=True)
    digest = hashlib.sha256(obj.read_bytes()).hexdigest()
    if digest != a.sha256:
        raise ValueError('Input object differs from accepted build')
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    log = out/'audit.log'
    tc = a.sdk.resolve()/SDK_TOOLS
    cxx, nm, elf = (tc/('arm-none-eabi-'+name) for name in ('g++','nm','readelf'))
    result = {'scope':'OFFLINE_SDK_LINK_AUDIT', 'input_sha256':digest,
              'status':'FAILED', 'target_executed':False, 'rtos_integrated':False}
    try:
        result['compiler'] = run([cxx,'--version'],log).splitlines()[0]
        header = run([elf,'-h','-A',obj],log)
        if not all(s in header for s in ('ELF32','ARM','REL (Relocatable file)',
                                         'Tag_ABI_VFP_args: VFP registers')):
            raise ValueError('Expected hard-float ARM relocatable')
        initial = unresolved(nm,obj,log)
        result['input_undefined'] = initial
        result['input_undefined_count'] = len(initial)
        libraries = []
        for name in ('libstdc++.a','libsupc++.a','libgcc.a','libc.a','libm.a'):
            path = Path(run([cxx,*ARM_FLAGS,'-print-file-name='+name],log).strip())
            if not path.is_absolute() or not path.is_file():
                raise ValueError('SDK archive unavailable: '+name)
            libraries.append(path)
        result['archives'] = {p.name:{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
                              for p in libraries}
        linked = archive_link(cxx, ARM_FLAGS, obj, libraries, out, log)
        remaining = unresolved(nm,linked,log)
        result['remaining_undefined'] = remaining
        result['new_undefined'] = sorted(set(remaining)-set(initial))
        result['resolved_original'] = sorted(set(initial)-set(remaining))
        (out/'undefined-demangled.txt').write_text(run([nm,'-u','-C',linked],log))
        sections = run([elf,'-W','-S','-r',linked],log)
        (out/'sections-relocations.txt').write_text(sections)
        result['tls_indicators'] = sorted({line.strip() for line in sections.splitlines()
                                          if 'R_ARM_TLS' in line or '.tdata' in line or '.tbss' in line})
        result['tls_runtime_symbols'] = [s for s in initial+remaining if 'tls' in s.lower() or 'aeabi_read_tp' in s]
        if a.review_zip:
            with zipfile.ZipFile(a.review_zip) as z:
                info = z.getinfo('core1/symbols.txt')
                if info.file_size > 2*1024*1024:
                    raise ValueError('Baseline symbol list too large')
                baseline = defined_symbols(z.read(info).decode('utf-8'))
            result['present_in_011c_core1_symbols'] = sorted(set(remaining)&baseline)
            result['absent_from_011c_core1_symbols'] = sorted(set(remaining)-baseline)
        result['linked_sha256'] = hashlib.sha256(linked.read_bytes()).hexdigest()
        result['status'] = 'AUDIT_COMPLETE'
    finally:
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--object',required=True,type=Path)
    p.add_argument('--sha256',required=True)
    p.add_argument('--sdk',type=Path,default=Path.home()/'vclp/sdk/Luckfox-Lyra-202610')
    p.add_argument('--review-zip',type=Path)
    p.add_argument('--out',required=True,type=Path)
    print(json.dumps(audit(p.parse_args()),indent=2))


if __name__ == '__main__':
    main()
