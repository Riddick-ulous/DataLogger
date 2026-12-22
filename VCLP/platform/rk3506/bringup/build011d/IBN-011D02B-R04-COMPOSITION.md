# BUILD-011D-02B R03 result / R04 exact-component composition

Operator R03 result from 2026-12-17 at commit 5f025a20902db79c860410a731b486482c4fe911:
all three SDK links and the inherited FIT/ELF/BIN review passed. The new
RT-Thread allocator static gate passed, including all 18 required call
edges, no unresolved symbols, 1440 bytes of unwind index, and a private
Core1 heap address extent of 845216 bytes (0x03a31a60..0x03b00000).
64 KiB application and 256 KiB RTOS reserve are budgets, not partitions or
measured free space. The only remaining reported gate failure was both
non-Core1 binary identities. Core0 changed to 132912 bytes and Core2 to
37104 bytes. Generated source isolation was corrected in R02; the exact
cause of remaining binary nondeterminism is not established by the logs.
Do not treat the changed binaries as equivalent or relax hash comparison.

R04 selects the exact Core0/Core2 payloads of the physically booted 011C
FIT, pinned to the original independently reviewed archive SHA256
83158d119d140dc226e0016ac631b57cd227994d9d9289edfce02afb5a0e77e5.
Reuse only R03 Core1 ELF/BIN (pinned to the actual operator output).
Revalidate shared generated main, board, IRQ/GIC/trap source and all
three configurations plus ITS against the old archive; stop on mismatch.
Validate the R03 source FIT and three payload identities, original Core1
ELF identity, ARM EABI5 hard-float private PT_LOAD region and objcopy
payload equality. Rerun SDK source pin and allocator static acceptance.
Create an evidence-only canonical inline FIT via the existing qualified
R02A host-side serializer and parser. Reparse and verify all payloads and
canonical equality. Core0/2 are reused bytes, not accepted rebuilt variants.
The original failed R03 result is preserved. No new SDK compilation,
bootstrap change, U-Boot package, firmware publication, transfer or reset.

This is a distinct composition acceptance, not proof of deterministic
SDK builds or mixed-image runtime interoperability. The R03 Core1
selfcheck is retained but not called at startup. Physical execution,
TLS, exception, stack, actual heap budget and IPC qualification remain
open. Do not deploy the R04 image merely to exercise an inert link probe;
next execution candidate needs a separate reviewed startup mechanism
and exact-image deployment admission. Existing 011C RAM deployment stays
unchanged until an explicit new activation decision.

Local evidence: 22/22 unittest methods PASS on Python 3.13 (16 prior
R03 tests plus six R04 tests). Actual historical archive and pinned FIT
helpers were used; baseline raw and canonical FIT identities reproduced.
Replacement payload is a synthetic fixture only; rejects wrong baseline,
wrong R03 payload, altered FIT, wrong ARM core, region overflow and
soft-float ELF. First invocation from a flat scratch directory failed on
existing builder path assumptions; rerun in repository-shaped directory
passed. Actual R03 ELF/BIN not available locally, so actual composition
and shared-file equality must be checked on the operator's WSL system.
No full host runtime, plan validation, CI or target execution this turn.
