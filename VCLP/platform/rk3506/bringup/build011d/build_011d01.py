"""Compile the actual Central static runtime composition, never deploy/flash.

Host mode runs the native ABI fixture and actual runtime selfcheck. ARM mode
uses the SDK's own GCC toolchain and emits a relocatable link/undefined-symbol
report, not a bootable RTOS image.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SDK_TOOLS = 'prebuilts/gcc/linux-x86/arm/gcc-arm-none-eabi-10-2020-q4-major-x86_64-linux/bin'
ARM_FLAGS = ['-mcpu=cortex-a7', '-marm', '-mfpu=neon-vfpv4', '-mfloat-abi=hard']


def run(command, log):
    command = [str(x) for x in command]
    print('RUN:', ' '.join(command), flush=True)
    with log.open('a', encoding='utf-8') as stream:
        stream.write('RUN: '+repr(command)+'\n')
        stream.flush()
        result = subprocess.run(command, cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, errors='replace', timeout=180)
        stream.write(result.stdout)
    print(result.stdout, end='', flush=True)
    result.check_returncode()
    return result.stdout


def build(a):
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    log = out / 'build.log'
    result = {'scope': '011D01_STATIC_RUNTIME_BUILD_ONLY', 'mode': a.mode,
              'target_executed': False, 'rtos_integrated': False, 'project_activation': False,
              'status': 'FAILED'}
    try:
        generated = out / 'generated'
        run([sys.executable, HERE/'generate_profile.py', generated], log)
        common = ['-O2', '-Wall', '-Wextra', '-I'+str(ROOT),
                  '-I'+str(ROOT/'contracts/abi'), '-I'+str(generated), '-I'+str(HERE)]
        if a.mode == 'host':
            cc, cxx = a.cc, a.cxx
            flags = []
        else:
            tc = a.sdk.resolve() / SDK_TOOLS
            cc, cxx = tc/'arm-none-eabi-gcc', tc/'arm-none-eabi-g++'
            flags = ARM_FLAGS + ['-ffreestanding']
        result['cc'] = run([cc, '--version'], log).splitlines()[0]
        result['cxx'] = run([cxx, '--version'], log).splitlines()[0]
        app = out/'gain_app.o'
        run([cc, '-std=c11', '-Werror', *common, *flags, '-c', HERE/'gain_app.c', '-o', app], log)
        if a.mode == 'host':
            fixture = out/'gain_app_fixture'
            run([cc, '-std=c11', '-Werror', *common, HERE/'test_gain_app.c', app, '-o', fixture], log)
            run([fixture], log)
            result['abi_fixture'] = 'PASS'
            bit_test = out/'scalar_bit_cast_test'
            run([cxx, '-std=c++20', '-Werror', *common, HERE/'test_scalar_bit_cast.cpp',
                 '-o', bit_test], log)
            run([bit_test], log)
            result['scalar_bit_cast_test'] = 'PASS'
        core, slice_object = out/'runtime.o', out/'static_slice.o'
        # Do not impose -fno-exceptions or -fno-threadsafe-statics: this gate
        # exposes the real portability demands of the unchanged runtime.
        for source, output in ((ROOT/'core/runtime/host.cpp',core), (HERE/'static_slice.cpp',slice_object)):
            run([cxx, '-std=c++20', *common, *flags, '-c', source, '-o', output], log)
        if a.mode == 'host':
            exe = out/'static_slice_test'
            run([cxx, '-std=c++20', *common, HERE/'test_static_slice.cpp', core, slice_object, app,
                 '-pthread', '-o', exe], log)
            run([exe], log)
            result['central_runtime_selfcheck'] = 'PASS'
        else:
            linked = out/'static_runtime.arm.o'
            run([cxx, *ARM_FLAGS, '-r', '-nostdlib', core, slice_object, app, '-o', linked], log)
            nm, readelf = tc/'arm-none-eabi-nm', tc/'arm-none-eabi-readelf'
            attributes = run([readelf, '-h', '-A', linked], log)
            (out/'elf.txt').write_text(attributes)
            if ('ELF32' not in attributes or 'ARM' not in attributes or 'REL (Relocatable file)' not in attributes
                    or 'Tag_ABI_VFP_args: VFP registers' not in attributes):
                raise ValueError('ARM relocatable/hard-float attributes differ')
            defined = run([nm, '--defined-only', linked], log)
            undefined = run([nm, '-u', linked], log)
            (out/'undefined.txt').write_text(undefined)
            names = {line.split()[-1] for line in defined.splitlines() if line.split()}
            if not {'vclp_get_app_v1','vclp_get_api_v1','vclp_011d_static_selfcheck'} <= names:
                raise ValueError('Static app/runtime entry symbols missing')
            result['arm_relocatable_sha256'] = hashlib.sha256(linked.read_bytes()).hexdigest()
            result['remaining_undefined_symbols'] = len(undefined.splitlines())
            result['central_runtime_selfcheck'] = 'NOT_RUN_ON_ARM'
        result['status'] = 'PASS'
    finally:
        (out/'result.json').write_text(json.dumps(result, indent=2)+'\n')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode', choices=('host','arm'), required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--sdk', type=Path, default=Path.home()/'vclp/sdk/Luckfox-Lyra-202610')
    p.add_argument('--cc', default='gcc')
    p.add_argument('--cxx', default='g++')
    a = p.parse_args()
    print(json.dumps(build(a), indent=2))


if __name__ == '__main__':
    main()
