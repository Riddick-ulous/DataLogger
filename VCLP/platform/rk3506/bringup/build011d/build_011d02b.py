"""Final SDK link gate for Core1, using the existing 011C AMP builder.

The retained C++ entry is NOT called. No transfer, reset, flash, package
publication or persistent target changes. Only build artifacts in evidence.
"""
import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

from build_011d01 import ARM_FLAGS, SDK_TOOLS

HERE = Path(__file__).resolve().parent
PREFIX = 'BUILD-011D-02B-R03-LINK'
OBJECT = '615e6d7d562fc2d244f00f92a5841d8f38e62cde6a318d5bd4812fb4cca0af58'
LEGACY = '8df7e07c46ce9c62f0f27154a04ada180d82aa365e538c0a4c572b7ce76801db'
CAN_BUILDER = '57fad7233e94d2471317219b6955366e3548dc8ff1604b7ba8adea07b6a8d56c'
BASE_MAIN = 'd0302a0a3fdadd459cac1118a9cd0978e864498b7aea3af9f343514eeea704e2'
SCONSTRUCT = '83d7d1f2f97128de2a68279494a8b4af07b23dcc14336fc0cffd865848ad699a'
LIBRARIES = {
    'libstdc++.a': '50a4a516b8c845c912b77aee5fdce34359afa50c7b6b9c4ee099d444f49ff53d',
    'libsupc++.a': 'fa287e0e37ce18803cc36a3fa90d41a7a8fb0777e86cf0ac87c190bf3f24b366',
    'libgcc.a': 'f213e41df073be963d27ffc326b6d674d0ac3f4a1b3bd72a696ee7e8f103f1aa',
    'libc.a': '4696d35f0d690c4cc36a5258a257c08ead6236f1efa4ce7147620982debcca54',
    'libm.a': '5738eed601dab6ee04cb1e3427c48025fc6172c0b77a0b63b4871368a9bf19ff',
}
WRAPPED = ('_close_r','_fstat_r','_isatty_r','_lseek_r','_read_r','_write_r')
BASE_OTHER = {0:'144459fd438eb274bcfeb827d6ac94ff4f824c3feebff78540dd9f6e62602ce1',
              2:'22b9f9686e4a068296a3edd6af317accdf1e4f263f3a52bb4c68cfc3d82328db'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned_module(path, digest, name):
    require(sha(path.read_bytes()) == digest, 'Pinned helper differs: '+str(path))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def patch_main(raw, adapter):
    require(sha(raw) == BASE_MAIN, 'Expected exact 011C generated main')
    anchor = b'static int vclp_native_main(void)\n{'
    require(raw.count(anchor) == 1, 'Native main anchor mismatch')
    return raw + b'\n#if defined(VCLP_NATIVE_AMP) && VCLP_CORE_ID == 1\n' + adapter + b'\n#endif\n'


def patch_sconstruct(raw, obj, libs):
    require(sha(raw) == SCONSTRUCT, 'SDK SConstruct differs from audited baseline')
    anchor = b'DoBuilding(TARGET, objs)'
    require(raw.count(anchor) == 1, 'SCons build anchor mismatch')
    # Append archives after the normal object list. Do not prelink libc into
    # the runtime object: let the real SDK/RTOS symbols satisfy references first.
    extra = ' -Wl,-u,vclp_011d_link_probe '
    extra += ' '.join('-Wl,--wrap='+name for name in WRAPPED)
    extra += ' -Wl,--start-group '
    extra += ' '.join(shlex.quote(str(p)) for p in libs) + ' -Wl,--end-group'
    insertion = ('\n# Temporary 011D Core1 link-only composition\n'
                 'objs = list(objs) + [env.File('+repr(str(obj))+')]\n'
                 'if not isinstance(env["LINKCOM"], str) or "$SOURCES" not in env["LINKCOM"]:\n'
                 '    raise RuntimeError("Unexpected SCons LINKCOM; inspect actual command")\n'
                 'env["LINKCOM"] += '+repr(extra)+'\n')
    return raw.replace(anchor, insertion.encode()+anchor, 1)


@contextmanager
def temporary_source(path, expected, updated):
    original = path.read_bytes()
    require(sha(original) == expected, 'Unexpected SDK source: '+str(path))
    try:
        path.write_bytes(updated)
        yield
    finally:
        path.write_bytes(original)
        require(path.read_bytes() == original, 'SDK source restoration failed')


def install_link_hook(builder, obj, libs, out, adapter):
    original_helper = builder.helper
    events = []
    def helper(name, expected):
        module = original_helper(name, expected)
        if name != 'vclp_build006cd':
            return module
        original_run = module.run
        def run(cmd, cwd, env, log):
            if (env.get('CUR_CPU') == '1' and cmd and str(cmd[0]) == 'scons'
                    and any(str(arg).startswith('-j') for arg in cmd[1:])):
                path = Path(cwd)/'SConstruct'
                raw = path.read_bytes()
                patched = patch_sconstruct(raw, obj, libs)
                (out/'SConstruct.original').write_bytes(raw)
                (out/'SConstruct.core1').write_bytes(patched)
                source = Path(cwd)/'applications/main.c'
                main_raw = source.read_bytes()
                main_patched = patch_main(main_raw, adapter)
                (out/'main.core1.c').write_bytes(main_patched)
                with temporary_source(path, SCONSTRUCT, patched):
                    with temporary_source(source, BASE_MAIN, main_patched):
                        original_run(cmd, cwd, env, log)
                events.append('core1-link-complete')
            else:
                original_run(cmd, cwd, env, log)
        module.run = run
        return module
    builder.helper = helper
    return events


def call(cmd):
    return subprocess.check_output([str(x) for x in cmd], text=True, timeout=180)


def audit_symbols(defined, undefined):
    """Historical R01 separate-arena acceptance, retained for failure replay."""
    rows = {}
    for line in defined.splitlines():
        fields = line.split()
        if len(fields) == 4:
            address, size, kind, name = fields
        elif len(fields) == 3:
            address, kind, name = fields
            size = '0'
        else:
            continue
        if re.fullmatch('[0-9a-fA-F]+',address) and re.fullmatch('[0-9a-fA-F]+',size):
            rows[name] = (int(address,16), int(size,16), kind)
    required = {'vclp_011d_link_probe','vclp_011d_static_selfcheck','vclp_get_app_v1',
                'vclp_get_api_v1','__wrap__sbrk_r','vclp_cpp_heap','__heap_begin','__heap_end',
                '__exidx_start','__exidx_end'}
    require(required <= rows.keys(), 'Final ELF symbols missing: '+str(required-rows.keys()))
    base, end = 0x03a00000, 0x03b00000
    arena, size, kind = rows['vclp_cpp_heap']
    begin, stop = rows['__heap_begin'][0], rows['__heap_end'][0]
    require(size == 65536 and arena % 16 == 0 and kind in ('b','B') and
            base <= arena < arena+size <= begin < stop == end and stop-begin >= 256*1024,
            'Private C++ arena or remaining RTOS heap outside budget')
    exidx_start, exidx_end = rows['__exidx_start'][0], rows['__exidx_end'][0]
    require(base <= exidx_start < exidx_end <= end and (exidx_end-exidx_start)%8 == 0,
            'Invalid ARM unwind index extent')
    unresolved = [line.split() for line in undefined.splitlines() if line.strip()]
    require(all(len(p)==2 and p[0] in ('w','v') for p in unresolved),
            'Strong unresolved final-link symbol: '+undefined)
    return {'cpp_heap_address':hex(arena),'cpp_heap_bytes':size,
            'rtos_heap_begin':hex(begin),'rtos_heap_bytes':stop-begin,
            'exidx_bytes':exidx_end-exidx_start,
            'undefined_weak':[p[1] for p in unresolved],
            'linked_runtime_support':sorted(n for n in rows if n.startswith(('__cxa_', '__emutls_', '__malloc_', '__wrap__')) or n == '__gxx_personality_v0')}


def build(a):
    obj = a.object.resolve(strict=True)
    require(obj.is_file() and sha(obj.read_bytes()) == OBJECT, 'Accepted 011D ARM object required')
    sdk = a.sdk.resolve(strict=True)
    tc = sdk/SDK_TOOLS
    tools = a.tools.resolve(strict=True)
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    result = {'scope':'CORE1_FINAL_SDK_LINK_ONLY','status':'FAILED','input_sha256':OBJECT,
              'target_executed':False,'runtime_entry_called':False,'activation_authorized':False,
              'project_activation':False,'tls_qualified':False,'exception_runtime_qualified':False}
    try:
        from rtos_allocator import SDK_ALLOCATOR_SOURCES, audit as audit_rtos_allocator
        from audit_011d02b_failure import direct_routes, map_context
        result['sdk_allocator_sources'] = {}
        for name, digest in SDK_ALLOCATOR_SOURCES.items():
            actual = sha((sdk/name).read_bytes())
            require(actual == digest, 'SDK allocator source differs: '+name)
            result['sdk_allocator_sources'][name] = actual
        libraries = []
        for name,digest in LIBRARIES.items():
            p = Path(call([tc/'arm-none-eabi-g++',*ARM_FLAGS,'-print-file-name='+name]).strip()).resolve(strict=True)
            require(p.is_file() and sha(p.read_bytes()) == digest, 'SDK archive differs: '+name)
            libraries.append(p)
        legacy = pinned_module(tools/'vclp_build011a_r02b_r02.py',LEGACY,'vclp_011d_legacy')
        can = pinned_module(HERE.parent/'build011c/vclp_build011c_can.py',CAN_BUILDER,'vclp_011d_can')
        legacy.PREFIX = PREFIX
        builder,gate = legacy.builder(False)
        original_patch = builder.patch
        adapter = (HERE/'rtos_link_adapter.c').read_bytes()
        builder.patch = lambda raw: can.patch(original_patch(raw))
        events = install_link_hook(builder,obj,libraries,out,adapter)
        def runs():
            return {p.resolve() for p in gate.ROOT.glob(PREFIX+'-*') if p.is_dir()
                    and re.fullmatch(PREFIX+r'-\d{8}-\d{6}',p.name)}
        before = runs()
        argv = sys.argv[:]
        try:
            sys.argv = [str(HERE/'build_011d02b.py'),'--sdk',str(sdk),'--jobs',str(a.jobs)]
            builder.main()
        finally:
            sys.argv = argv
            # Keep the actual failing SDK run discoverable as well.
            result['legacy_runs'] = sorted(str(p) for p in runs()-before)
        new = runs()-before
        require(len(new) == 1 and events == ['core1-link-complete'], 'Expected exactly one Core1 integration link')
        run = new.pop()
        result['legacy_evidence'] = str(run)
        cd,ee = gate.helper('vclp_build006cd'),gate.helper('vclp_build006e_r02')
        candidate,hashes = gate.validate(run,sdk,builder,cd,ee)
        local = Path.home()/'vclp/build'/run.name
        elf = local/'core1/rtthread.elf'
        defined = call([tc/'arm-none-eabi-nm','-S','--defined-only',elf])
        undefined = call([tc/'arm-none-eabi-nm','-u',elf])
        (out/'core1-symbols.txt').write_text(defined)
        (out/'core1-undefined.txt').write_text(undefined)
        (out/'core1-sections.txt').write_text(call([tc/'arm-none-eabi-readelf','-W','-S','-l','-A',elf]))
        # Save identities before evaluating either independent acceptance gate.
        result['core1_elf_sha256'] = sha(elf.read_bytes())
        result['core1_bin_sha256'] = hashes['core1.bin']
        result['other_core_binary_identity'] = {str(i):hashes[f'core{i}.bin']==digest for i,digest in BASE_OTHER.items()}
        result['core_binary_sha256'] = {str(i):hashes[f'core{i}.bin'] for i in range(3)}
        disassembly = call([tc/'arm-none-eabi-objdump','-d',elf])
        routes = direct_routes(disassembly)
        (out/'allocator-routes.json').write_text(json.dumps(routes,indent=2)+'\n')
        mapping = (local/'core1/rtthread.map').read_text(errors='replace')
        (out/'allocator-map.txt').write_text(map_context(mapping))
        result.update(audit_rtos_allocator(defined,undefined,routes))
        require(all(result['other_core_binary_identity'].values()),'Non-Core1 binary differs; inspect build before proceeding')
        result['status'] = 'FINAL_LINK_PASS_NOT_EXECUTED'
    except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as error:
        result['error'] = str(error)
        raise
    finally:
        (out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--object',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--tools',type=Path,default=Path('/mnt/d/VCLP/Tools'))
    p.add_argument('--sdk',type=Path,default=Path.home()/'vclp/sdk/Luckfox-Lyra-202610')
    p.add_argument('--jobs',type=int,default=8)
    print(json.dumps(build(p.parse_args()),indent=2))


if __name__ == '__main__':
    main()
