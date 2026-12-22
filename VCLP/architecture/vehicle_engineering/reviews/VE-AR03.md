# VE-AR03 — Model interfaces, state management and solver architecture

Status: OWNER_ACCEPTED. D01–D12 accepted, including explicit real-time timing/placement and typed compact data requirements. Review base 5120a6f5f1d1ad88bc6a7161e377466b121af51a.

| Decision | Status | Principle |
|---|---|---|
| AR03-D01 | OWNER_ACCEPTED | Common model descriptor, typed optional capability interfaces. |
| AR03-D02 | OWNER_ACCEPTED | Explicit instance-owned native state; external backend state via declared lifecycle/state capabilities; no hidden globals. |
| AR03-D03 | OWNER_ACCEPTED | Side-effect-free native evaluation, explicit accepted state commit; specialized deterministic implementation allowed. |
| AR03-D04 | OWNER_ACCEPTED | Specialized solver/executor classes over common physical contracts; deterministic executor is not general numerical solver. |
| AR03-D05 | OWNER_ACCEPTED | Pre-resolved static real-time execution plans, deterministic complete path with justified minimum and maximum execution durations, build-time analysis and resource-planner-compatible partitioning/placement; no dynamic dependency resolution, allocation or lookup in cyclic path. |
| AR03-D06 | OWNER_ACCEPTED | Detect algebraic loops before execution; resolve by domain-specific methods, RT prefers analytical/reduced/precomputed solutions; unresolved RT loops block admission; apply D05 timing/placement constraints. |
| AR03-D07 | OWNER_ACCEPTED | Domain-specific integration, analytical discretization and explicit fixed step for RT, reuse existing offline solvers; D05 timing/placement constraints apply. |
| AR03-D08 | OWNER_ACCEPTED | Multi-rate execution with explicit sample/hold/data handover, reuse existing VCLP time and scheduler. |
| AR03-D09 | OWNER_ACCEPTED | Explicit discrete states/events, execution-specific transition semantics; no universal dynamic RT event infrastructure. |
| AR03-D10 | OWNER_ACCEPTED | Explicit initial conditions with provenance/quality, versioned checkpoints and replay; checkpoint/rollback capabilities declared. |
| AR03-D11 | OWNER_ACCEPTED | Independently qualified numerical profiles; FP64 reference, FP32/mixed precision where suitable; use typed bool/bit, unsigned/signed integers, enums, bitsets and fixed point where semantics/range warrant rather than floats for discrete quantities. |
| AR03-D12 | OWNER_ACCEPTED | Typed model status, validity and resource-appropriate diagnostics; no silent substitutions, extrapolation or convergence claims; operational failure response separate. |

## D05–D07 — Build-time real-time analysis and resource allocation

Owner requires the entire cyclic RT calculation path to be deterministic, with defensible minimum and maximum durations and deliberate placement compatible with the resource allocator. Offline analysis may trade speed against fidelity; RT must be admitted before deployment. Build/configuration-time analysis should expose partitionable computation groups, dependency and data-locality edges (e.g. CAN-source node), period/phase/deadline, resource demand and timing evidence, not automatically split arbitrary code. Proposed implementation detail: preserve atomic state/commit groups; placement granularity is existing whole tasks, or explicitly designed task partitions with approved snapshot/publish and rate semantics. No independent scheduler, no live migration, no use of reserved system core for user calculation. Use existing resource manager; extend contracts only through its owner. Distinguish structural boundedness, BCET/WCET bounds, observed extrema, execution budget and end-to-end response latency. Compilation can establish graph/loop bounds and static allocation, not target WCET by itself. Target-specific timing evidence must cover branches, interrupts/preemption, cache/DDR, IPC, logging and concurrent load; justify conservative bounds and reject unknown/unadmitted paths. Proposed partition analysis includes transfer size/rate, freshness, latency/jitter, state ownership, task affinity, memory/stack/workspace, synchronization and mandatory system reserves. Preserve the existing four user cores and 500-us CAN RX-to-user contract. AR06 will review precise handover, planning and admission interfaces. No concrete timing budgets or partition algorithm approved here.

### Existing VCLP integration evidence

Integration head f1f14299e9bc62ccb19588247d1e2e6bd5fc1885, read-only inspection (no merge):

- [VCLP/core/admission/resources.py](https://github.com/Riddick-ulous/DataLogger/blob/f1f14299e9bc62ccb19588247d1e2e6bd5fc1885/VCLP/core/admission/resources.py): WP1.10 evaluate checks declared resource vectors and per-core utilization budgets; physical_timing UNKNOWN, not a physical timing proof.
- [VCLP/core/scheduler/README.md](https://github.com/Riddick-ulous/DataLogger/blob/f1f14299e9bc62ccb19588247d1e2e6bd5fc1885/VCLP/core/scheduler/README.md): WP1.07 host scheduler uses fixed cores and simulated execution cost; target WCET/preemption/AMP open.
- [VCLP/services/deployment/manifest.py](https://github.com/Riddick-ulous/DataLogger/blob/f1f14299e9bc62ccb19588247d1e2e6bd5fc1885/VCLP/services/deployment/manifest.py): Deployment manifest references resource artifact and admission callback. No new resource manager required.
- [VCLP/architecture/text/VCLP_Architekturbaseline_Rev1.6.md](https://github.com/Riddick-ulous/DataLogger/blob/f1f14299e9bc62ccb19588247d1e2e6bd5fc1885/VCLP/architecture/text/VCLP_Architekturbaseline_Rev1.6.md): Architecture already defines manual placement/admission followed by optimization assistant for whole tasks, no live migration, task/signal graph, core affinity, transfer and deadlines.

Existing admission checks are necessary, not sufficient for deadline assurance; CPU utilization alone does not establish response-time or end-to-end guarantees. Proposed extension is an input contract to the existing Configuration Compiler/Resource Manager, not another authority.

## D11 — Semantic and representation types

Owner explicitly accepts compact integral and binary types for discrete data. Physical floating-point precision is separate from semantic data type. Use bool/logical flags for binary quantities, bitsets or packed bit fields for suitable storage/wire layouts, fixed-width integers for counters, indices, enumerations and integer time, and qualified fixed point where useful. A logical one-bit value does not imply a native independently addressable one-bit C++ object; define representation at the storage/IPC boundary. Avoid compiler-dependent bitfield layout as a public ABI. Packing must account for read-modify-write, atomicity, ownership, alignment, endianness and timing cost. No unnecessary floating-point encoding of events or enums. FP64 reference applies to physical numeric computations, not all signal types. Existing signal catalog and ABI representations remain authoritative; any extensions need owner review.

## Remaining details

Model signatures, exact execution plan schema, timing method, partitioning and communication contracts, budgets, numerical tolerances and target measurements remain to be qualified. Offline solvers retain explicit failure/quality and reproducibility even when no hard deadline applies. External backend rollback is optional and declared; non-rollback models cannot be used with algorithms requiring rollback. No build, plan validator or target test performed. Parent ADRs and VE-WP00 remain open. Next AR04 parameter and setup architecture.
