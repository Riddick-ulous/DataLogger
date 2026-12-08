# WP1.04 Signal Store — host reference

`store.hpp` preallocates up to 65,536 slots. A slot has one configured writer
owner and type. `publish` rejects a wrong owner/type or concurrent writer;
`read` returns a coherent value/quality/source/RX-time snapshot or reports
retry exhaustion. The published value remains unchanged after a rejection.
Neither operation allocates memory or performs I/O. Configuration must finish
before publisher/reader threads start.

The Linux x86_64 host build measured **4,194,304 bytes** of slot storage for
65,536 entries. This excludes the `Store` object and allocator overhead. The
CTest `signal_store_reference` exercises slot 65,535, capacity rejection,
owner/type rejection and concurrent reads/writes. The implementation uses
atomic fields and a version counter to avoid torn host snapshots.

`evaluate_timing` derives age and RX latency only when the time service
confirms a known source and matching domain/epoch. Unknown, unsynchronized or
future source times add `TIME_UNCERTAIN`; exceeding `max_age_ns` adds `STALE`.
The original publication and its quality are preserved. A zero source time
is valid when `source_known` is true. The caller must supply time provenance;
this helper does not establish synchronization itself.

`evaluate_replacement` is a host-only effective-value view for an explicit,
typed replacement with source ID and expiration. It never writes to the Store
or promotes an invalid original. It marks a selected valid replacement with
`SUBSTITUTED` and returns the original publication separately. Missing,
expired, wrong-type, invalid or anonymous replacements leave the effective
value equal to the original. Activation, bounds, authorization, priority and
history belong to the future override manager; this helper does not select
sources autonomously or change the approved ABI.

For a fixed epoch and catalog generation, `publish` rejects duplicate or
backward source sequence numbers, leaving the last snapshot unchanged. Modular
32-bit wrap is accepted. A producer can explicitly signal reinitialization
with the ICD `SOURCE_RESET` quality bit; a new epoch or generation also starts
a new sequence context. The store does not infer a boot-ID change or invent a
GAP bit from sequence jumps. A transport/capture adapter must establish those
facts and preserve their events.

The host test counts global `new`/`new[]` calls around 1,000 Publish/Read
iterations after store construction and observes zero additional calls. This
is host evidence for this direct code path, not target allocation, blocking
or WCET proof.

After the pinned host build, `python ci/run_signal_store_bench.py` executes
10,000 additional Publish/Read pairs, captures elapsed host nanoseconds,
allocation delta and reserved slot bytes in `out/host/signal-store-bench.json`.
It is a reproducible host microbenchmark, not a target latency bound.

This is not a target runtime or a complete WP1.04 implementation. A7 atomic
lock-freedom, cache topology, WCET, selective replication, timing regions,
original/effective override views, history and reset
events still require implementation and their specified acceptance tests.
