# BUILD-011D-02A result / 02B Core1 final SDK link candidate

2026-12-17 operator audit result for exact 011D01 R02 ARM relocatable
615e6d7d562fc2d244f00f92a5841d8f38e62cde6a318d5bd4812fb4cca0af58:
all 27 original symbols resolved by the five pinned SDK multilib archives;
20 new undefined symbol names (7 transactional-memory, 3 unwind/index,
10 syscall symbols). Archive-resolved object SHA256
9b95fa4bd63310c44dd7ecabc45f7ad3d2c8c46d55b19b330fbd3d031a05a769.
The prior audit did not preserve weak/strong classification in its JSON;
final ELF must distinguish these. `__emutls_get_address` resolved, not TLS
qualification; absence of TLS ELF relocations is consistent with emulated
TLS. No independent object/ELF bytes or full host result received.

Actual archived 011C Core1 ELF symbol list includes __exidx_start/end,
_getpid_r, _kill_r, _exit, RT-Thread heap and thread APIs; the build log
shows newlib 3.3.0 and SDK newlib syscalls.o. Reuse SDK implementations for
process/unwind support. Use the original 27-undefined runtime object, not
the archive-resolved object, so the existing RTOS definitions can satisfy
references before C/C++ archives are searched.

02B implements Core1-only link adapter with a provisional 64 KiB aligned
private newlib heap arena, owner/IRQ-gated bounded signed break adjustment,
and explicit EBADF on unsupported file/console operations. GNU ld --wrap
redirects the reentrant interfaces without replacing the SDK syscalls.o.
The one-shot owner-binding probe calls the actual 011D static selfcheck,
but it is **only retained by the linker, never called during startup**.
No dummy successful file I/O, no nosys archive, no new global SDK patch,
no reduced exception or ABI contract. The one-thread break gate alone
is not sufficient to enforce all malloc/free/TLS operations. Newlib
reentrancy/locks, emutls owner semantics, exception unwind and constructor
startup, dedicated user thread stack/priority, runtime allocation budget
and recovery must be qualified before physical execution.

The builder replays pinned 011C sources, injects only the Core1 adapter and
adds the original runtime object to the existing SDK SCons object list.
The five pinned SDK archives are appended as a linker group, with explicit
--wrap flags, only during the Core1 build. The exact SConstruct source is
restored in finally; original and temporary versions saved in evidence.
The inherited builder restores its generated main/board/IRQ/config files
and produces an evidence-only candidate. Do not run competing SDK builds
or kill the build process forcibly (manual source restoration may be
required after an uncatchable termination). No firmware-directory publish.

Final build gate: actual executable ELF and inherited FIT/private-region
checks; required app and runtime symbols; no strong unresolved symbols;
actual bounded heap wrapper branch evidence; 64 KiB arena aligned and
inside private Core1 before the RTOS heap; >=256 KiB remaining RTOS heap
(provisional build-gate reserve, not actual heap utilization); nonempty
8-byte ARM unwind index; unchanged Core0/Core2 binary hashes compared to
011C. Retain weak symbols, map, disassembly, section list and error evidence
for review. A successful link does not authorize booting the evidence FIT.

Actual local verification: GCC 14.2.0 / Python 3.13, seven unit methods PASS
including real host ld --wrap with separate vendor definition, C11/UBSan
exact adapter with fake RTOS owner/IRQ and reent headers (positive/negative
heap bounds, ptrdiff extremes, one-shot owner, denied I/O), hook isolation,
source restoration, patch structure and symbol/heap audit. Initial mock
assertion used unsigned negative heap size; corrected the test cast and
reran, PASS. Replayed exact archived 011C generated main byte-for-byte;
recovered exact pinned SDK SConstruct from old source audit, applied and
compiled its patched Python syntax. Legacy builder prefix retag checked.
SCons is not available locally. No actual SDK link, native RTOS/newlib test,
full Central runtime regression, plan validation, CI or target execution
in this increment. RT-A stays running 011C. No WP closure.

From VCLP/ under WSL: `python3 platform/rk3506/bringup/build011d/build_011d02b.py
--object <accepted static_runtime.arm.o> --out <new evidence directory>`.
On failure inspect result.json and the SDK core build logs in legacy_runs.
