# Native runtime host reference

The C ABI adds the SDK 1.1 accessor. The runtime compares the opaque
argument with the invocation context on the calling thread before reading
context fields. A native C fixture links separately and executes via the
host lifecycle and scheduler. Task inputs come from the existing Store.
The task stages validated scalar outputs and commits them as a batch to
the dedicated coherent-memory SPSC ring. A preallocated receiver validates
and applies the batch to the Store, then calls the post-commit observer.

The host scheduler supplies the simulated deadline outcome. Commit and
receiver dispatch are separate. A regular Store read has per-slot
semantics. The receiver callback is the supported whole-batch observation
boundary. Core-to-core cache maintenance, source-boot/resync envelopes,
group snapshots, parameters and independent TX/events remain open.

A standard task allows 256 inputs, 64 outputs and 256 calls to publish.
The caller supplies fixed admitted bounds before construction. Host
validation checks the scalar counts and ring storage. Target admission
must also account for core time, IPC throughput, memory and interference.
