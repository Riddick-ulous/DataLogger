# BUILD-011D-02B R03 — RT-Thread allocator integration

## R01 evidence / decision

The operator's read-only audit of the actual retained R01 ELFs reproduced
all three ELF-to-binary payloads and reported no unresolved Core1 symbols.
Core1 ELF SHA256 ac99aff87324675d76026f4a6a4c78682c4b9f5917be30d5258d48209b115d08.
The direct-branch evidence shows operator new -> malloc -> named ARM/Thumb
veneer -> _malloc_r -> rt_malloc -> rt_smem_alloc. Corresponding reentrant
free/realloc/calloc and exception malloc/free paths were also reported.
The original sbrk-based private arena was not part of this allocation
path. Its removal by section GC is consistent with the final symbols;
it is not a missing C++ library. `rt_malloc`/`rt_free` include RT-Thread
mutex calls. This evidence is not a real-time latency or nonallocation proof.

R01 linker symbols: heap begin 0x03a31a60, end 0x03b00000, extent
845216 bytes (825.40625 KiB); this is address space, not measured free heap.
Core0/Core2 binary mismatch in R01 remains a separate failed criterion.
No R01 firmware acceptance, boot or activation.

For this initial static slice use the SDK's existing RT-Thread heap,
private to Core1, not a second sbrk-based allocator. The earlier 64 KiB
separate C++ arena was a provisional implementation choice, not a frozen
project requirement. Replace it with a provisional 64 KiB application
allocation budget plus at least 256 KiB RTOS reserve, both checked against
linked heap extent; these are not enforced independent partitions or live
usage measurements. Runtime accounting/admission and absence of dispatch-
path allocations must be separately implemented and verified before
production use. No SDK allocator source modification. Keep single-shot
probe startup guard and explicit unavailable-I/O policy. No call to the
probe during startup. No claim of TLS, exception, thread-stack or dynamic
heap qualification. Emulated TLS still needs an actual RTOS owner test.

## Implementation / acceptance

Pin the four actual SDK allocator source hashes reported by the operator.
Reuse pinned SDK libraries and the accepted 011D01 object. Remove sbrk
wrapper/arena; retain R02 Core1-only source patch and exact Core0/Core2
binary identity requirements. The new static ELF gate verifies named
branch edges through the SDK allocator stack, required symbols within the
Core1 image, unwind index, 320 KiB minimum linked heap extent and no
strong undefined symbols. ARM/Thumb veneer names are evidence of the
static path, not execution proof. Preserve full allocator route and map
excerpts and all three hashes before verdict. Historical separate-arena
checker remains available only for the original failure audit. R03 uses
a distinct evidence prefix. Failed gate still prevents acceptance.

## Executed local verification

Python 3.13: 16/16 unittest methods pass (7 updated SDK integration/legacy
checker tests, 3 read-only audit tests, 6 new allocator gate tests). Actual
host GCC C11/UBSan adapter checks owner/IRQ guard and unavailable I/O;
actual GNU ld wrap test retained. New gate fixtures exercise reported
routes, named veneers, missing/diverted edges, heap and unwind bounds,
obsolete arena, symbol presence, weak/strong undefined distinction.
These are host fixtures, not a real SDK build or ELF execution. Operator's
reported R01 ELF bytes/complete map not independently received here.
Full plan validation, full repository CI, R03 SDK build, physical target
execution and project activation remain open. No WP closure.
