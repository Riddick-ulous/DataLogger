"""Static final-link gate for the proven SDK Newlib -> RT-Thread heap path.

This is not a dynamic allocation limit or RTOS execution qualification.
"""
import re

# Exact source hashes measured by the operator's 02B-R01 read-only audit.
SDK_ALLOCATOR_SOURCES = {
    'rtos/components/libc/compilers/newlib/syscalls.c': '35eeb8fcf07612089b134fbf89456c844a7df6df9ac3ef837c11e11035200785',
    'rtos/components/libc/compilers/common/cstdlib.c': 'ad059676b8031d976b81d1af1d2a5e55e5a17d887e0c69846c20e168580fc293',
    'rtos/src/kservice.c': '201d69582a1cbc15bf15692fb8606fb0a14d79217088ccdee96e5879af57929c',
    'rtos/src/mem.c': '9a6b6b536d434b2aedce184fd379e82b2ce2d4618d0567165866b0cc50837dd8',
}
BASE = 0x03a00000
END = 0x03b00000
MIN_RTOS_RESERVE = 256 * 1024
PROVISIONAL_APP_BUDGET = 64 * 1024
# Both budgets must fit; neither is an enforced partition.
REQUIRED_EDGES = {
    '_Znaj': '_Znwj', '_Znwj': 'malloc', '_ZdaPv': '_ZdlPv',
    '_ZdlPvj': '_ZdlPv', '_ZdlPv': 'free',
    '__cxa_allocate_exception': 'malloc', '__cxa_free_exception': 'free',
    'malloc': '_malloc_r', 'free': '_free_r', 'realloc': '_realloc_r',
    '_malloc_r': 'rt_malloc', '_free_r': 'rt_free',
    '_calloc_r': 'rt_calloc', '_realloc_r': 'rt_realloc',
    'rt_calloc': 'rt_malloc', 'rt_malloc': 'rt_smem_alloc',
    'rt_free': 'rt_smem_free', 'rt_realloc': 'rt_smem_realloc',
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def symbols(text):
    result = {}
    for line in text.splitlines():
        fields = line.split()
        if len(fields) == 4:
            address, size, kind, name = fields
        elif len(fields) == 3:
            address, kind, name = fields
            size = '0'
        else:
            continue
        if re.fullmatch('[0-9a-fA-F]+', address) and re.fullmatch('[0-9a-fA-F]+', size):
            result[name] = (int(address, 16), int(size, 16), kind)
    return result


def canonical(name):
    # GNU ld names interworking veneers __<symbol>_from_thumb/arm. Report
    # this as named static call-path evidence, not execution of the veneer.
    match = re.fullmatch(r'__(.+)_from_(?:thumb|arm)', name)
    return match[1] if match else name


def audit(defined, undefined, routes):
    rows = symbols(defined)
    required = {'vclp_011d_link_probe', 'vclp_011d_static_selfcheck', 'vclp_get_app_v1',
                'vclp_get_api_v1', '__heap_begin', '__heap_end', '__exidx_start',
                '__exidx_end', '__emutls_get_address', 'rt_system_heap_init'}
    required.update(REQUIRED_EDGES)
    required.update(REQUIRED_EDGES.values())
    require(required <= rows.keys(), 'Final ELF symbols missing: '+str(sorted(required-rows.keys())))
    require(not {'vclp_cpp_heap', '__wrap__sbrk_r'} & rows.keys(), 'Obsolete allocator present')
    begin, stop = rows['__heap_begin'][0], rows['__heap_end'][0]
    require(BASE <= begin < stop == END and begin % 16 == 0 and
            stop-begin >= MIN_RTOS_RESERVE+PROVISIONAL_APP_BUDGET,
            'Core1 RTOS heap extent/budget invalid')
    x, y = rows['__exidx_start'][0], rows['__exidx_end'][0]
    require(BASE <= x < y <= begin and (y-x)%8 == 0, 'Invalid ARM unwind index extent')
    unresolved = [line.split() for line in undefined.splitlines() if line.strip()]
    require(all(len(p)==2 and p[0] in ('w','v') for p in unresolved),
            'Strong unresolved final-link symbol: '+undefined)
    observed = {}
    for caller, target in REQUIRED_EDGES.items():
        require(BASE <= rows[caller][0] < begin and BASE <= rows[target][0] < begin,
                'Allocator symbol outside linked Core1 image: '+caller)
        candidates = routes.get(caller, [])
        matches = [name for name in candidates if canonical(name) == target]
        require(matches, 'Allocator call path missing: '+caller+' -> '+target)
        require(not any(canonical(name) in ('_sbrk','_sbrk_r','__wrap__sbrk_r')
                        for name in candidates), 'Unexpected break allocator: '+caller)
        observed[caller] = matches
    return {'allocator_policy':'SDK_NEWLIB_RTTHREAD_CORE_PRIVATE_HEAP',
            'allocator_static_edges':observed,
            'rtos_heap_begin':hex(begin), 'rtos_heap_bytes':stop-begin,
            'provisional_app_budget_bytes':PROVISIONAL_APP_BUDGET,
            'minimum_rtos_reserve_bytes':MIN_RTOS_RESERVE,
            'app_heap_isolation_enforced':False, 'runtime_heap_usage_measured':False,
            'exidx_bytes':y-x, 'undefined_weak':[p[1] for p in unresolved],
            'linked_runtime_support':sorted(n for n in rows if n.startswith(('__cxa_', '__emutls_', '__malloc_', '__wrap__')) or n == '__gxx_personality_v0')}
