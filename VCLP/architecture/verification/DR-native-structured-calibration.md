# Decision request · Native curve and map access

**Status** Proposed for review. The scalar SDK remains the approved host
baseline. This request affects WP1.03, WP1.05, WP1.06, WP1.07, WP3.06,
WP3.07 and WP3.08. References include AR14/27/42, IR07, ICD-07,
CAL07–09 and CAL13–15, and the approved runtime API decision.

ICD-07 requires an immutable snapshot, atomic activation of axes and
values, and actual task lookup inputs for Active Cell. The Catalog and
Dataset code already validate the structured objects. The approved
`param_read(ctx, handle, out, len)` contract validates the declared type
size but defines no native byte layout for a structured object, no fixed
dimension admission, and no ABI or task-budget rules for interpolation.
No approved source specifies boundary behavior, axis order in a native
buffer, or numerical rounding. The current binding compiler admits scalar
types and the native bank stores one 64-bit scalar per binding.

| Alternative | Trade-off |
| --- | --- |
| Generated fixed-size value layouts under the existing accessor | Preserves ABI table shape. Requires target-layout checks, exact size metadata and admission for worst-case full-object copies per invocation. |
| Add a versioned bounded copy operation with explicit slices | Transfers only requested data. Requires a new ABI entry and a rule pinning all slices to the same revision. |
| Add a versioned runtime lookup operation | Avoids copying tables into every app. Requires a shared interpolation, extrapolation and rounding contract, plus bounded cost and Active Cell instrumentation. |

**Recommendation** Adopt generated fixed-size copy layouts for an initial
admitted profile and leave interpolation to the application until shared
behavior is approved. Before implementation, agree on integer/float fields,
byte and axis order, offsets, alignment, maximum table dimensions and the
per-release copy admission model. Generated accessors must preserve snapshot
coherence and leave output buffers untouched on size or capability failures.
No pointer leaves the runtime address space.

Acceptance should cover independent C/C++/Rust compilation, independent
expected vectors for scalar/curve/map revisions, distinct target layouts,
invalid axis and shape, exact size checks, stale handles, failed releases,
abort and rollback, MDF/DAQ parity, and worst-case copy cost on the target.
Architecture baseline calibration, ICD-07, SDK/binding artifact contract,
and the affected WP tests need synchronized revisions before activation of
a structured ABI.
