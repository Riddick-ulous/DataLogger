# Proposed ADR register

All decisions are provisional. No accepted ADR or interface change is implied. Full machine-readable [register](architecture-decisions.json).

## VE-ADR-001 — Shared model core

**PROPOSED.** One physics definition for three solver types. Alternatives: separate per-solver equations; shared domain kernel. Proposed: Shared kernel with solver-owned state and method. Trade-offs: Migration complexity; consistency and independent qualification. Verification: Model contracts; V1/V2 equivalence.

## VE-ADR-002 — Language and host boundary

**PROPOSED.** Reuse Python UI while enabling deterministic native plant. Alternatives: Python-only; C11; C++20 native; MATLAB runtime. Proposed: Python orchestration plus portable native C-compatible host interface; evaluate C11 vs C++20 before selection. Trade-offs: FFI and build complexity; no application ABI changes. Verification: Toolchain prototype, resource and numerical tests.

## VE-ADR-003 — Units and frames

**PROPOSED.** Legacy signs/units inconsistent or unclear. Alternatives: retain legacy globally; translate at adapters; implicit conversion. Proposed: SI and explicit right-handed frames with source adapter. Trade-offs: Contract work and historical equivalence. Verification: Per-model sign cases and unit round trips.

## VE-ADR-004 — State ownership

**PROPOSED.** Trial/rejected integration steps must not mutate committed state. Alternatives: hidden state; mutable singleton; caller-owned state. Proposed: Caller-owned state with explicit initialization, transition and accepted commit. Trade-offs: More explicit interfaces; test reproducibility. Verification: Rejected-step and parallel determinism tests.

## VE-ADR-005 — Track and domain mapping

**PROPOSED.** Spatial and time series require explicit mapping. Alternatives: time-only; implicit index alignment; directed track revision. Proposed: Versioned geometry and explicit time/distance projection with quality. Trade-offs: Projection ambiguity and discontinuities need handling. Verification: Analytical track geometry, alignment tests.

## VE-ADR-006 — Data/parameter and map contracts

**PROPOSED.** Legacy MAT/TIR and large maps exceed assumed capacity. Alternatives: reuse FL07 for all; ad hoc data structs; typed domain maps. Proposed: Versioned typed parameter/map contract; do not modify FL; rights and capacity gates. Trade-offs: Separate model data from Calibration authority; adapter effort. Verification: Schema, shape, axes, limits and memory tests.

## VE-ADR-007 — Solver separation

**PROPOSED.** Spatial, time, RT integration have different requirements. Alternatives: one universal solver; independent physics; shared model contracts. Proposed: Spatial, dynamic and fixed-step orchestration over shared physics. Trade-offs: Method-specific capability and convergence management. Verification: Legacy regression, analytic and refinement cases.

## VE-ADR-008 — Native SIL integration

**PROPOSED.** Must run actual ECU apps and preserve runtime contracts. Alternatives: synthetic outputs; separate scheduler; existing Virtual ECU. Proposed: Extend WP5.03 adapter with actual native execution; FMI via WP5.05. Trade-offs: Dependency on approved binding and FL08 where applicable. Verification: Actual closed-loop capture, timing and causality tests.

## VE-ADR-009 — Result storage and series

**PROPOSED.** Measured and predicted sources must be distinguishable. Alternatives: fake sessions; standalone format; existing reader adapter plus manifest. Proposed: Typed run manifest with WP4.09 adapter; evaluate MDF/array storage options; Python recorder unchanged. Trade-offs: Owner coordination and explicit quality/provenance. Verification: Round trip, large-file, quality and existing reader tests.

## VE-ADR-010 — SysInspect UI ownership

**PROPOSED.** Avoid duplicate visualization stack. Alternatives: new app; MATLAB GUI port; extend existing workspaces. Proposed: Extend WP4.09/10 services and workspace/display infrastructure. Trade-offs: UI API compatibility, async orchestration. Verification: Vertical slice, cursor, cancellation and regression tests.

## VE-ADR-011 — Verification and validation

**PROPOSED.** Legacy presence is not independent proof. Alternatives: port equality only; single lap metric; staged V1–V4. Proposed: V1 analytical verification, V2 numerical regression, V3 historical validation, V4 new physical validation; integrated system and RT checks are separate system qualification evidence. Trade-offs: Rights-cleared fixtures and independent holdout required. Verification: Evidence schema and repeatability review.

## VE-ADR-012 — Execution fidelity and optimization

**PROPOSED.** Offline speed and RT predictability differ. Alternatives: max fidelity everywhere; solver-specific duplication; capability-based fidelity. Proposed: Composable fidelity variants and immutable study runs; no RT claim without measured target budgets. Trade-offs: Variant qualification and scheduling cost. Verification: Convergence, optimization replay and measured target WCET.

## VE-ADR-013 — Model interface and capability negotiation

**PROPOSED.** Explicit algebraic evaluation, derivatives/residuals, events, status and versioned capability constraints. Alternatives: Universal opaque callback; solver-specific interfaces; typed capability contracts. Proposed: Typed model capability contracts with pure evaluation and separately accepted state transition. Trade-offs: Contract complexity and explicit adapter versioning. Verification: Model descriptor review, compatibility and invalid-capability tests.

## VE-ADR-014 — Function Library integration

**PROPOSED.** FL01–07 frozen; FL08 admission and positive connected MDF remain open. Alternatives: Duplicate primitives; edit FL; qualify and reuse existing FL only. Proposed: Reuse qualified primitives via WP1.12; domain physics lives outside FL; no FL08 merge here. Trade-offs: May defer dependent features; larger maps handled by domain contract. Verification: Pinned FL evidence, owner acceptance and native regression where applicable.

## VE-ADR-015 — Model migration and qualification

**PROPOSED.** Legacy behavioral parity and physical correctness are independent. Alternatives: Correct during port; freeze all defects; two-stage migration. Proposed: First reproduce named historical behavior and document defects; then introduce separately qualified corrected variant. Trade-offs: Maintaining variants and golden references until migration complete. Verification: Pinned MATLAB reference, independent analytic/numerical/physical comparison.

## VE-ADR-016 — Deterministic execution

**PROPOSED.** RT and SIL must have explicit causal order and measured admission. Alternatives: Wall clock driven; new scheduler; existing virtual time and fixed step. Proposed: Reuse existing runtime scheduling; integer time, explicit sample/hold, bounded plant and measured target admission. Trade-offs: RT fidelity restrictions; owner review and scheduling cost. Verification: Repeated native replay, event order, target WCET and memory.
