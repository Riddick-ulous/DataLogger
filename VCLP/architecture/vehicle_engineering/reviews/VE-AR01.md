# VE-AR01 — Software, language and component architecture

Status: OWNER_ACCEPTED. D01–D08 accepted as architecture principles. D07 revised functional-domain separation accepted; D08 reuse-first strengthened by owner. No parent ADR or product implementation released. Review base 1b433855511dcd7d6ed46b24dd8c366af4ce279d.

| Decision | Owner disposition | Architecture principle |
|---|---|---|
| AR01-D01 | OWNER_ACCEPTED | C++20 native model core; retain C11 Function Library and Python engineering orchestration |
| AR01-D02 | OWNER_ACCEPTED | Modular Library Architecture with optional distributed experiment execution |
| AR01-D03 | OWNER_ACCEPTED | Strict separation of Domain Contracts, Physics, Vehicle Assembly, Numerics, Solver and Engineering Applications |
| AR01-D04 | OWNER_ACCEPTED | Independently versioned C facade for external integration; coarse-grained and batch-capable calls |
| AR01-D05 | OWNER_ACCEPTED | Hybrid composition with immutable resolved model topology during execution |
| AR01-D06 | OWNER_ACCEPTED | Independent simulation instances, local workers as primary parallelism and optional later acceleration |
| AR01-D07 | OWNER_ACCEPTED | Separate efficient real-time functions/models/calculations for operational control and torque path from higher-fidelity pre-/post-event engineering; execution role is distinct from fidelity |
| AR01-D08 | OWNER_ACCEPTED | Reuse first: assemble existing suitable implementations behind backend boundaries; justify custom development |

## D07 refinement: operational role is independent of model fidelity

Accepted owner requirement: distinguish efficient real-time functions/models/calculations, e.g. torque path and traction control, from pre-event setup simulation and post-event engineering that require richer information. A shared architecture does not require the same numerical model in every context. Use shared physical equations where appropriate, versioned reduced-order and detailed variants otherwise.

Accepted functional execution domains (FED-01–04 respectively):

| Role | Purpose | Constraints |
|---|---|---|
| RT_CONTROL | On-vehicle time-critical operational calculation, estimators and limits in existing native application paths | Causal, task deadline, bounded execution/memory, no runtime allocation/blocking I/O in critical path; input quality, failure behavior and explicit admission under existing runtime. Model result is not itself actuator authority. |
| RT_PLANT | Deterministic SIL/HIL plant and virtual sensors | Separate from actual controller; causal fixed/multi-rate simulation, explicit sample/hold, qualified step budget and target, no implicit live-vehicle deployment. |
| LIVE_ANALYSIS | Non-critical online monitoring and engineering diagnostics | Latency target and explicit quality/freshness; isolate from hard real-time resources, no implicit control dependency; asynchronous or decimated processing permitted. |
| OFFLINE_ENGINEERING | Pre-event setup simulation, post-event reconstruction, fitting, parameter studies and optimization | No hard-real-time deadline, optional adaptive/noncausal analysis explicitly labeled; still bounded failure handling and reproducible configuration. No direct operational control authority. |

Separate axes: execution role (where and why), model fidelity (what physics and states), numerical profile (F32/F64, solver, step). High fidelity can be real-time if admitted; low fidelity is not automatically real-time. SIL need not run in wall-clock real time. For an identical physical quantity use common units, frames and semantics, but allow role-specific required inputs and optional outputs. Reduced models may be generated from detailed models via fitting, lookup or reduction, with separately qualified errors and envelopes. Offline analysis may use future samples; live and RT control cannot. No automatic promotion from offline model to operational control. Existing runtime/calibration/signal and actuator authority remains intact. No target budget, task cadence, or safety behavior is accepted by this note.

Proposed qualification: versioned descriptor with role, fidelity, input requirements, validity, precision, memory/workspace, iteration bounds and per-target evidence; admission at configuration/deployment. Compare reduced models to independent reference/measurement in relevant operating conditions, not just average error. Protect runtime deadlines and logging. Detailed budgets and error limits remain open for AR03/06/07. The owner accepted the revised D07 principle; descriptor details and specific qualification thresholds remain proposed.

## D08 — Reuse first (owner accepted)

Prefer assembly, adaptation and integration of suitable existing implementations over custom development. Reuse existing VCLP and LTS assets where admitted, and established third-party models, solvers and numerical algorithms behind defined backend boundaries. New implementations require a technical justification. Proposed selection process: evaluate contractual fit, rights/licensing, numerical evidence, maintenance, dependencies and applicable target/resource constraints; record a justified exception if no suitable implementation can be used. No blanket approval of external libraries, historical coefficients or target use; frozen FL and existing owner boundaries remain intact.

All AR01 decisions accepted at design-principle level. No target qualification or Rev 1.0 release. Next: VE-AR02 physical core and vehicle assembly.
