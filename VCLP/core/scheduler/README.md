# WP1.07 host scheduler foundation

`host.hpp` executes the existing `vclp_task_entry_t.step` ABI hook in a
deterministic four-core host schedule. Cyclic releases follow ICD-02
`epoch_anchor + phase + k × period`. Releases sort by time, then fixed
core, then descending priority and task ID. A late release is flagged
or skipped with `VCLP_TIMEOUT`. An event task declares queue depth, minimum
arrival spacing and a maximum number of accepted events per rolling second.
A full queue returns `VCLP_NO_RESOURCE` and increments its counter. Rate
violations return `VCLP_DENIED` and are counted separately. Accepted
events retain FIFO order. Injection and dispatch run on the same host
thread between calls. Registration finishes before the first run.

An optional task snapshot preallocates an entry per subscribed Store slot.
Dispatch copies coherent per-slot values and timing before invoking the
hook, filters by deployment generation, exposes a read-only task view and
closes it when the hook returns. It supplies no cross-slot coherence.
Unreadable or missing entries stay unavailable in this internal view.
The SDK accessor and end-of-task publication are pending decisions A/B.

Execution cost is an explicit simulated input. The host runner processes
release times through the requested horizon, even if a serialized release
has a later simulated start. Target preemption, WCET and AMP remain open.
