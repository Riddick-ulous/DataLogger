# WP1.07 host scheduler foundation

`host.hpp` executes the existing `vclp_task_entry_t.step` ABI hook in a
deterministic four-core host schedule. Cyclic releases follow ICD-02
`epoch_anchor + phase + k × period`; the higher logical priority runs first
on a core at the same release time. Core IDs are fixed, and a late task is
marked `deadline_missed` or skipped with `VCLP_TIMEOUT`. A test checks phase,
priority, misses, replay at the same time and illegal configuration.

The execution cost is an explicit simulated input, not a measured WCET.
Event queues, snapshots, staged publication, lifecycle, preemption and target
RTOS scheduling are not implemented. This host reference does not meet full
WP1.07 acceptance or the 500 µs target contract.
