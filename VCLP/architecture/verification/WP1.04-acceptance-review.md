# WP1.04 acceptance review — Linux host, 2026-12-07

This review uses the unchanged WP1.04 manifest and test specifications. The
fixed-slot Store is a host reference, not the target implementation. CTest
`signal_store_reference` is the executed test; the suite report records its
source commit and toolchain.

| Criterion | Host evidence | Remaining gap | Classification |
| --- | --- | --- | --- |
| SIG-001 capacity, selective materialization, RAM | 65,536 slots including 65,535; 4,194,304 slot bytes on Linux x86_64 | Selective timing/override/history regions and target RAM measurement | Implementation incomplete |
| SIG-002 type/owner rejection | Wrong type/owner leave prior snapshot unchanged | Target integration | Hardware-independent acceptance satisfied for the reference; physical verification pending |
| SIG-003 concurrent read/publish/reset | 100,000 publications with concurrent reader, mixed quality and source-sequence reset; coherent value/time/quality assertions | Cross-node producer identity, boot-ID adapter and target atomicity | Hardware-independent acceptance satisfied for the reference; physical verification pending |
| SIG-004 source/RX/unsync/stale/override | Known/unknown/future/unsync timing tested; explicit replacement view preserves original and marks `SUBSTITUTED` | Override manager, bounds/dependencies, activation/release/history and group semantics | Implementation incomplete |
| SIG-005 fast path | 1,000 Publish/Read iterations after init observe no `new`/`new[]`; direct code path has no network call | Target allocation/blocking/WCET instrumentation, longer mixed-load benchmark | Implementation incomplete; physical verification pending |
| REG-07 failed real CAN source | Missing/invalid original is not silently made valid; only explicit valid replacement can produce an effective substituted view | Real CAN adapter, timeout and simulation-disable integration | Implementation incomplete; physical verification pending |

No criterion is marked fully accepted. The replacement view is deliberately a
pure host helper; it does not authorize or activate an override. The ABI,
distributed calibration and RT contracts remain unchanged.
