# BUILD-011D-02B R01: SDK link/FIT success, acceptance failed

Operator console evidence (2026-12-17, BUILD-011D-02B-LINK-20261217-232947,
commit 43cb244cc5bc0b7d7ba23fd1892c473057591ae1): all three SCons compile/link
runs, ELF-to-binary checks and FIT gate passed. Final additional acceptance
failed because `__wrap__sbrk_r` and `vclp_cpp_heap` are missing in Core1 ELF.
The allocator provider actually used is not established by the console tail.
The missing wrapper and arena are consistent with section GC when another
allocator satisfies references; this is a hypothesis, not proof. Forcing
retention alone cannot demonstrate that allocation uses the private heap.
Do not activate this image. No runtime execution, TLS or exception PASS.

Observed binary digests (operator reports, not locally received):

- Core0 132928 B: 57abbf599c848ac189a484baeda348d6f22c31af5550544ef3a19c4917b0a1ba.
- Core1 136224 B: 73ef88f947d4fc511facc63608f1ac6377ff49f472c0c253cee6057e5242c88a.
- Core2 37088 B: 852ca1feb68859a87cfd52391bc848580197ac3a709ed0debf55f0706494a937.

Core0 and Core2 differ from the accepted 011C binaries. The original source
insertion also shifted the native main lines (2818 -> 2910) for all builds;
this is a possible contributor, not an isolated cause of binary changes.
Revised build hook supplies the exact 011C main bytes to Core0/2 and changes
main.c only during Core1 compile/link, with both SConstruct and main.c
restored in nested finally scopes. Core1 adapter appended after the original
source so all prior line numbers remain intact. Archive main.can.c remains
the unchanged 011C source; main.core1.c in the separate 02B evidence records
the actual temporary Core1 source. Strict non-Core1 binary identity and
private-heap/call-site acceptance unchanged. Do not rerun this builder yet:
the allocation-route problem is still open.

New offline audit of retained failed build: verify original core binary
hashes, archived ELF hashes and actual objcopy payload equality; collect
Core1 undefined/defined symbols, direct branch and tail-call evidence for
operator new/delete, malloc-family, RTOS allocator, unwind allocations and
emulated TLS; map provider excerpts, section list and bounded copies of
relevant actual SDK allocator/syscall sources. Indirect call targets not
established by branch parser. The audit never accepts the candidate.

Local Python 3.13 tests: all seven previous 02B host tests rerun with the
revised hook; three new audit parser tests passed. 10/10 total. Mock source
isolation covers exact bytes and restoration; actual SDK core identity,
allocator route, full runtime regression, plan validator, CI and physical
run not executed here. RT-A stays running 011C. No WP closure.
