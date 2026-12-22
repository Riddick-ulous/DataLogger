# BUILD-011D-02B R04 result / 011D-03A first execution candidate

Operator R04 output reported both reused non-Core1 binary identities true;
canonical FIT/component SHA256
513b4a96eed9db435cbf020e1496e5ad5cf10a4501ab93d04381e83a055c95ee,
307326 bytes. Rebuilt R03 non-Core1 payloads rejected. Only the tail of
result.json was supplied; the new builder independently requires the exact
R04 image and canonical payload identities. R04 is a composition-only
milestone, not target execution.

03A links the same accepted 011D01 R02 ARM runtime object, using pinned
SDK libraries and the existing RT-Thread allocator gate. Core1 adds a
one-shot static RT-Thread task, 16 KiB aligned stack, priority 12, 5-tick
round robin slice. This is a provisional qualification stack, not a
measured high-water mark or the 500-us scheduler. Core0 remains the
management and physical CAN owner, but is deliberately rebuilt to add a
bounded execution-result reporter; Core2 is selected byte-for-byte from
the original 011C archive. No change to bootloader or persistent firmware.

An isolated SN00-only diagnostic mailbox occupies 36 bytes at offset
0x1a00 in the existing uncached shared bootstrap region; known 011C
bootstrap header/handoff, IPC results at 0x1840 and SG results at 0x1900
(3 x 64 bytes) do not overlap this window. It is not a new production IPC
ABI. It relies on the existing full-SoC reset zeroing the shared bootstrap
region; no unilateral core restart. Core0 owns request; Core1 owns phase
and result, with existing ARM memory barriers. No clearing of peer-owned
fields. Core0 requests execution once only after the management service is
ready, validated RAM handoff role RT-A/source=1, CAN live mask 3, all three
heartbeats healthy, and legacy worker stopped. Core1 consumes the request
only after the legacy stop handshake, in its existing main heartbeat loop.
The static worker calls the original vclp_011d_link_probe and actual
vclp_011d_static_selfcheck. Core0 periodically reports [D03-RESULT] and
[D03-HEAP] via the existing UART/management log. A nonzero selfcheck result
or thread init/start failure remains latched; no retry. A hang remains
nonterminal and is not PASS even if management heartbeats advance.

Selfcheck uses internally injected CAN frames, real Central DBC/Store,
static ABI lifecycle and calibrated outputs 22/33. It does not prove
physical CAN reception, production IPC, periodic RT release/deadline,
remote calibration, or complete project activation. Heap total/used/peak
are SDK-wide Core1 RT-Thread counters, not per-app allocation or measured
stack use. Explicit exception unwinding, constructor initialization,
TLS isolation across threads and reentrancy remain separate runtime gates.
The test itself may expose a fault; no uncontrolled automatic restart.

The builder uses exact baseline source replay and R04 component checks,
existing SDK/FIT/ELF/BIN gate, pinned allocator source files, exact shared
configuration comparison, Core1 hard-float/private PT_LOAD and allocator
checks, static stack bounds, worker-to-probe direct branch and Core0 log
markers. It discards rebuilt Core2, composes a canonical inline FIT and
reparses all payloads. Build-only: no operator approval for this new image,
no deployment. During any later first activation CAN must be disconnected
because inherited invalid-handoff fallback includes active diagnostics.

Local evidence: 26/26 unittest methods PASS, including 22 prior regressions,
4 new tests: exact archived main source patch, composition using real old
Core2 with synthetic replacements, compiled C probe with mock RTOS for
request/health gating and for one-shot worker success/failure paths.
GCC C11 -O2 -Wall -Wextra -Werror -fsanitize=undefined. Exact legacy
builder chain reproduced the 011C main bytes. Actual SDK compile/link,
Core1 execution, actual R04 file, full Central host regression, CI and
plan validation unavailable/not run here. RT-A stays running 011C.
