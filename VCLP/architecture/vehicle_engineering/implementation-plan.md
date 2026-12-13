# Development plan — proposed

No product implementation authorized. VE-WP00 IN_PROGRESS; VE-WP01 REVIEW_PREPARATION_ONLY; VE-WP02–13 PROPOSED_NOT_STARTED. Existing project WP IDs are untouched. Full [machine-readable plan](implementation-plan.json) contains dependencies, interfaces, deliverables, verification and exits.

- **VE-WP00 — Phase 1 semantic closure:** Per-model contracts, callback attribution, data decoding/provenance, independent reference plan. Depends on Phase 1 review. Exit: All architecture-relevant uncertainties resolved or explicitly accepted by owner; evidence and applicable owner review recorded.
- **VE-WP01 — Architecture and interface acceptance:** Review ADRs, ownership boundaries, conventions and schemas. Depends on VE-WP00. Exit: Owner approval and no duplicate authority; evidence and applicable owner review recorded.
- **VE-WP02 — Track geometry and projection:** Qualify legacy track geometry helpers and explicit projection. Depends on VE-WP01. Exit: Analytic straight/circle, open/closed and ambiguity cases pass; evidence and applicable owner review recorded.
- **VE-WP03 — Vehicle setup and parameter/map import:** Typed setup, rights-cleared MAT/TIR/CSV migration and map contracts. Depends on VE-WP01. Exit: Version migration, bounds, rights, invalid-file cases pass; evidence and applicable owner review recorded.
- **VE-WP04 — Physics core and first aero/load models:** Portable model contract and qualified historical aero/load behavior. Depends on VE-WP01, VE-WP03. Exit: Analytic and legacy equivalence, sign/units and contact checks pass; evidence and applicable owner review recorded.
- **VE-WP05 — Tire and vehicle dynamics models:** MF5.2, combined slip, kinematics, wheel-load and inverse contracts. Depends on VE-WP03, VE-WP04. Exit: Rights-cleared coefficient fixture; contact, signs, continuity, convergence pass; evidence and applicable owner review recorded.
- **VE-WP06 — Powertrain brake and energy models:** Torque/gear/brake/battery loss balance, explicit active legacy paths. Depends on VE-WP03, VE-WP04. Exit: Signed power, charge/energy balance and constraint tests pass; evidence and applicable owner review recorded.
- **VE-WP07 — Spatial solver and historical LTS regression:** Backward/forward constraints, periodic convergence, legacy variant. Depends on VE-WP02, VE-WP04, VE-WP05, VE-WP06. Exit: Analytic cases, independent reference, grid convergence and legacy regression pass; evidence and applicable owner review recorded.
- **VE-WP08 — Result adapter and SysInspect vertical slice:** Typed simulation series, existing plots/workspace and provenance. Depends on VE-WP02, VE-WP03, VE-WP04, VE-WP07. Exit: Actual integration with existing data engine; cancel/failure and provenance verified; evidence and applicable owner review recorded.
- **VE-WP09 — Dynamic solver and model state extensions:** ODE/DAE and event handling, time-state variants. Depends on VE-WP04, VE-WP05, VE-WP06. Exit: Refinement, event causality, rejected-step and conservation tests pass; evidence and applicable owner review recorded.
- **VE-WP10 — Validation and real-data mapping:** Measured holdout and residual pipeline. Depends on VE-WP08. Exit: Independent rights-cleared measurement; aligned metrics/coverage reported; evidence and applicable owner review recorded.
- **VE-WP11 — Study and optimization orchestration:** Repeatable batch sweeps, objectives and constraints. Depends on VE-WP08. Exit: Seeded replay and invalid-run distinction verified; evidence and applicable owner review recorded.
- **VE-WP12 — Actual native SIL plant integration:** Fixed-step adapter to actual applications and Virtual ECU. Depends on VE-WP09. Exit: Actual outputs, deterministic scheduling and positive connected MDF evidence; no synthetic substitution; evidence and applicable owner review recorded.
- **VE-WP13 — RT qualification and deployment review:** Measure target runtime and resource budget. Depends on VE-WP12. Exit: Measured WCET, deadline, memory and overload within approved limits; evidence and applicable owner review recorded.

## Dependency graph
```mermaid
flowchart TD
 W00 --> W01
 W01 --> W02
 W01 --> W03
 W03 --> W04
 W01 --> W04
 W03 --> W05
 W04 --> W05
 W03 --> W06
 W04 --> W06
 W02 --> W07
 W04 --> W07
 W05 --> W07
 W06 --> W07
 W02 --> W08
 W03 --> W08
 W04 --> W08
 W07 --> W08
 W04 --> W09
 W05 --> W09
 W06 --> W09
 W08 --> W10
 W08 --> W11
 W09 --> W12
 W12 --> W13
```
Wnn corresponds to VE-WPnn. Dependency chain to slice: 00 → 01 → 03 → 04 → 05/06 → 07 → 08; 02 runs in parallel after 01. No duration estimates yet; not a timed critical path. Dynamic and native SIL can progress independently after model contracts and qualification; actual FL08 dependency remains separately controlled.

## First vertical slice
Rights-cleared analytic/test track, verified setup and reference input; actual existing reader -> track projection -> resolved experiment -> common aero/load/tire/powertrain models and QSS spatial solver -> typed result -> existing SysInspect display -> residual/provenance. Start with minimum supported fidelity; no claim that full MF5.2, full lap simulation or production GUI are already implemented. First qualify a straight acceleration/braking case and a simple constant-radius case; then closed lap with periodic convergence. Analytic fixture is verification, not real validation. Measured holdout and native SIL are separate milestones. Existing data engine regression required.
