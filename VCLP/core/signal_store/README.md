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

This is not a target runtime or a complete WP1.04 implementation. A7 atomic
lock-freedom, cache topology, WCET, selective replication, timing regions,
stale/unsync handling, original/effective override views, history and reset
events still require implementation and their specified acceptance tests.
