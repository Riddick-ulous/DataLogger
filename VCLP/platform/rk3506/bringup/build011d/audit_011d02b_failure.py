"""Read-only inspection of the retained failed 011D-02B SDK link.

No rebuild, SDK writes, target operations or acceptance override.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

from build_011d01 import SDK_TOOLS
from build_011d02b import BASE_OTHER, audit_symbols

RUN = 'BUILD-011D-02B-LINK-20261217-232947'
BIN = ('57abbf599c848ac189a484baeda348d6f22c31af5550544ef3a19c4917b0a1ba',
       '73ef88f947d4fc511facc63608f1ac6377ff49f472c0c253cee6057e5242c88a',
       '852ca1feb68859a87cfd52391bc848580197ac3a709ed0debf55f0706494a937')
ROOTS = ('_Znwj', '_Znaj', '_ZdlPv', '_ZdlPvj', '_ZdaPv', 'malloc', 'calloc', 'realloc',
         'free', '_malloc_r', '_calloc_r', '_realloc_r', '_free_r', '_sbrk',
         '_sbrk_r', '__wrap__sbrk_r', 'rt_malloc', 'rt_calloc', 'rt_realloc',
         'rt_free', 'rt_smem_alloc', 'rt_smem_realloc', 'rt_smem_free',
         '__cxa_allocate_exception', '__cxa_free_exception', '__emutls_get_address')
SYMBOL = re.compile(r'^(?:' + '|'.join(map(re.escape, ROOTS)) + r')(?:$|[.+]|_from_)')
HEADING = re.compile(r'^\s*[0-9a-fA-F]+ <([^>]+)>:$')
BRANCH = re.compile(r'\b(?:blx?|b(?:\.w|\.n)?|b(?:eq|ne|cs|cc|mi|pl|vs|vc|hi|ls|ge|lt|gt|le)(?:\.w)?)\s+(?:0x)?[0-9a-fA-F]+\s+<([^>]+)>')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def call(cmd):
    return subprocess.check_output([str(x) for x in cmd], text=True, timeout=180)


def direct_routes(disassembly):
    """Direct branches only, including tail calls; indirect calls are not proven."""
    current = None
    result = {}
    for line in disassembly.splitlines():
        match = HEADING.fullmatch(line)
        if match:
            current = match[1]
            continue
        match = BRANCH.search(line)
        if not current or not match:
            continue
        destination = match[1].split('+')[0]
        if destination == current:
            continue
        if SYMBOL.match(current) or SYMBOL.match(destination):
            result.setdefault(current, set()).add(destination)
    return {key: sorted(values) for key, values in sorted(result.items())}


def map_context(text):
    # Retain exact map excerpts including archive/object names preceding a symbol.
    pattern = re.compile(r'(?<![\w.])(?:' + '|'.join(map(re.escape, ROOTS)) + r'|vclp_cpp_heap)(?![\w.])')
    lines = text.splitlines()
    selected = set()
    for i, line in enumerate(lines):
        if pattern.search(line):
            selected.update(range(max(0, i-2), min(len(lines), i+2)))
    return '\n'.join(f'{i+1}: {lines[i]}' for i in sorted(selected))+'\n'


def audit(a):
    run = a.run.resolve(strict=True)
    require(run.name == RUN, 'Expected original failed 02B run')
    local = (a.local_build or Path.home()/'vclp/build'/run.name).resolve(strict=True)
    tc = a.sdk.resolve(strict=True)/SDK_TOOLS
    nm, objdump, objcopy, readelf = (tc/('arm-none-eabi-'+name) for name in ('nm','objdump','objcopy','readelf'))
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    result = {'scope':'FAILED_FINAL_LINK_READ_ONLY_AUDIT','status':'FAILED',
              'target_executed':False,'activation_authorized':False,'cores':{}}
    try:
        for i, expected in enumerate(BIN):
            core = local/f'core{i}'
            elf = core/'rtthread.elf'
            raw = (run/'candidate'/f'core{i}.bin').read_bytes()
            digest = sha(elf.read_bytes())
            evidence = (run/f'core{i}'/'elf-audit.txt').read_text()
            require(sha(raw)==expected and 'ELF SHA256 '+digest in evidence.splitlines()
                    and 'BIN SHA256 '+expected in evidence.splitlines(), 'Original core evidence mismatch')
            with tempfile.TemporaryDirectory() as temp:
                rebuilt = Path(temp)/'core.bin'
                subprocess.run([objcopy,'-O','binary',elf,rebuilt],check=True,timeout=180)
                require(rebuilt.read_bytes()==raw,'ELF payload mismatch')
            result['cores'][str(i)] = {'elf_sha256':digest,'bin_sha256':expected,
                                       'bin_bytes':len(raw),
                                       'matches_011c': expected==BASE_OTHER[i] if i in BASE_OTHER else None}
        elf = local/'core1/rtthread.elf'
        defined = call([nm,'-S','--defined-only',elf])
        undefined = call([nm,'-u',elf])
        disassembly = call([objdump,'-d',elf])
        mapping = (local/'core1/rtthread.map').read_text(errors='replace')
        routes = direct_routes(disassembly)
        (out/'symbols.txt').write_text(defined)
        (out/'undefined.txt').write_text(undefined)
        (out/'disassembly.txt').write_text(disassembly)
        (out/'allocator-map.txt').write_text(map_context(mapping))
        (out/'allocator-routes.json').write_text(json.dumps(routes,indent=2)+'\n')
        (out/'sections.txt').write_text(call([readelf,'-W','-S','-l','-A',elf]))
        result['root_routes'] = {name:targets for name,targets in routes.items() if SYMBOL.match(name)}
        result['allocation_callers'] = {name:targets for name,targets in routes.items()
                                        if not SYMBOL.match(name) and any(SYMBOL.match(t) for t in targets)}
        # The complete graph is saved; keep stdout bounded for copy/paste.
        result['allocation_caller_count'] = len(result['allocation_callers'])
        del result['allocation_callers']
        result['allocator_symbols'] = [line.strip() for line in defined.splitlines()
                                       if line.split() and (SYMBOL.match(line.split()[-1])
                                       or line.split()[-1] in ('vclp_cpp_heap','__heap_begin','__heap_end'))]
        result['undefined'] = undefined.splitlines()
        result['sdk_source'] = {}
        for rel in ('rtos/components/libc/compilers/newlib/syscalls.c',
                    'rtos/components/libc/compilers/common/cstdlib.c',
                    'rtos/src/kservice.c', 'rtos/src/mem.c'):
            path = a.sdk/rel
            if path.is_file():
                require(path.stat().st_size <= 512*1024,'Source outside audit bound')
                raw = path.read_bytes()
                destination = out/Path(rel).name
                destination.write_bytes(raw)
                result['sdk_source'][rel] = {'sha256':sha(raw),'bytes':len(raw)}
        try:
            result['prior_gate'] = audit_symbols(defined,undefined)
        except ValueError as error:
            result['prior_gate_error'] = str(error)
        result['status'] = 'AUDIT_COMPLETE_NOT_ACCEPTED'
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        result['error'] = str(error)
        raise
    finally:
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',type=Path,required=True)
    parser.add_argument('--local-build',type=Path)
    parser.add_argument('--sdk',type=Path,default=Path.home()/'vclp/sdk/Luckfox-Lyra-202610')
    parser.add_argument('--out',type=Path,required=True)
    print(json.dumps(audit(parser.parse_args()),indent=2))


if __name__ == '__main__':
    main()
