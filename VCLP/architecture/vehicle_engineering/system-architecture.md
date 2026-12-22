# Vehicle Performance Engineering — architecture baseline (DRAFT 0.1)

Status: proposed, not approved; Phase 1 remains OPEN. This branch is documentation-only. Existing VCLP ARCH/ICD/MIP, application ABI, Catalog, Calibration, MDF recorder, native runtime and work package boundaries remain authoritative. No new runtime or competing measurement format is introduced.

## Scope and separation
SysInspect becomes the engineering workbench for vehicle performance, not the owner of physical equations or native ECU execution. An immutable experiment definition resolves the vehicle, model configuration, setup, track, driver, environment and solver. The same physics components are composed by different simulation engines. Results are analyzed through existing SysInspect infrastructure. A simulation experiment is not a measured session.

```mermaid
flowchart TD
 UI[SysInspect workbenches] --> EXP[Experiment and study service]
 UI --> ANA[WP4.09/10 data and analysis services]
 EXP --> RES[Resolved vehicle, setup, track, model]
 EXP --> SOL[Solver orchestration]
 RES --> CORE[Shared model core]
 SOL --> CORE
 SOL --> RT[Existing Virtual ECU integration WP5.03]
 RT --> APP[Actual native ECU applications]
 APP --> RT
 SOL --> ART[Typed simulation result adapter]
 RT --> CAP[Existing capture and MDF path]
 CAP --> ANA
 ART --> ANA
 ANA --> UI
```

Dependency direction: UI -> application services -> domain contracts; solver -> physics contracts; physics -> mathematical primitives only. No physics dependency on Qt, file readers, CAN, MDF, ECU code, global mutable setup, or a particular solver. Importers translate external formats at an explicit boundary. Result access is through source-aware adapters. The existing Catalog supplies real signal identity; simulation-only quantities require explicit source namespace and mapping, not duplicate Catalog ownership.

## Logical components and integration
| Component | Responsibility and proposed placement | Existing owner / boundary |
|---|---|---|
| Track model and projection | Geometry, arc length, curvature, grade, sectors, closed/open topology, distance mapping | Extend SysInspect analysis; reuse candidate LTS helpers |
| Vehicle definition and setup | Versioned immutable resolved parameters, model composition, schema migration | Vehicle engineering domain; Calibration remains sole ECU calibration authority |
| Shared model core | Tire, aero, loads, suspension, powertrain, brake, energy, thermal, environment, driver/sensor/actuator abstractions | FL01–07 primitives only after qualified integration; domain equations separate |
| Quasi-static solver | Spatial constraints, acceleration/braking envelope, lap profile, sensitivity | New domain solver; historical LTS qualification |
| Dynamic solver | Time-domain ODE/DAE/event integration, plant state | New orchestration over same core |
| Real-time execution adapter | Fixed-step deterministic plant and virtual time | WP5.03 existing native runtime; WP5.05 FMI boundary |
| Study manager | Batch runs, parameter sweeps, objective and constraint evaluation, optimization | Above solver contracts; no duplicate model code |
| Result repository adapter | Immutable run metadata and typed series; measured session links | WP3.04 existing MDF path and WP4.09 data engine |
| Validation service | alignment, residuals, confidence, metrics and evidence | WP4.10 shared analysis |
| Workbenches | track, vehicle/setup, model diagnostics, lap, energy, replay, study | Existing Qt UI/workspace, no rewrite |

## Lifecycle and failure boundaries
Validate schema, provenance/rights, units, required model capabilities, track domain, solver compatibility and initial conditions before execution. Resolve inputs to immutable revisions and hash the configuration. Execution publishes progress and final or explicitly incomplete results. A canceled or failed run cannot masquerade as valid. Store configuration, software/build IDs, dependency lock, seed, solver settings, events and quality flags. Existing acquisition/capture/MDF and application ABI are unchanged; hardware/target qualification not inferred from host.

## Technology evaluation
C11: predictable FFI and allocation discipline, but verbose variant management. C++20: stronger types and generic composition, but ABI/toolchain and allocation complexity. Python: excellent orchestration, fitting, analysis and Qt integration, but unsuitable as an assumed deterministic plant boundary. MATLAB: reference behavior and authoring, not a required deployed runtime. Proposal: Python orchestration and existing UI, native portable core behind a narrow independently versioned host-facing C-compatible interface; prototype C11 versus C++ implementation and test cross-toolchain equivalence before selection. No changes to native ECU ABI. FMI only through the existing WP5.05 workstream; do not make an FMU a prerequisite for the native core. See [decisions](architecture-decisions.json).

## Approval condition
Close architecture-affecting Phase 1 gaps; approve physical contracts, file/series mapping, solver semantics and existing-owner integration; then accept ADRs explicitly. Before implementation create a separate authorized WP scope. See [closure](phase1-closure.md), [plan](implementation-plan.json) and [integration](integration-dependencies.md).

## Owner-accepted AR01 principles

See [VE-AR01](reviews/VE-AR01.md). C++20 native core, C11 FL, Python orchestration, modular library architecture, versioned independent C facade, frozen resolved topology, independent worker instances, separate Real-Time Control/Real-Time Plant/Live Engineering/Offline Engineering domains and reuse-first dependency selection. Earlier language-selection alternatives above are historical; target qualification and precise interfaces remain open. This draft is not Rev 1.0.

## Owner-accepted AR02 principles

[VE-AR02](reviews/VE-AR02.md): hybrid physical/signal interfaces, independently simulatable hierarchical components and systems, topology templates, explicit solver-owned coupling, separate physics/capability/control, external backends with mandatory license review and no purchased software, model registry and qualified substitution. Real-time cyclic equation solving and convergence iterations practically excluded. Detailed contracts pending.

## Owner-accepted AR03 principles

[VE-AR03](reviews/VE-AR03.md): optional typed model capabilities, explicit per-instance state and accepted commit, specialized solvers, static RT execution plan with build-time analysis of partition/placement and timing bounds integrated with existing resource manager, explicit multi-rate/events/checkpoint semantics, qualified numerical profiles and compact discrete types. No second scheduler or resource manager. Detailed contracts pending.

## Owner-reviewed AR04 principles

[VE-AR04](reviews/VE-AR04.md): hierarchical vehicle/component/setup data, typed resolution, reference frames and maps, derived dependencies, immutable provenance, uncertainty/sensitivity and hybrid metadata/artifacts. D11 adapter proposal pending; existing Calibration authority unchanged. Alternative physical estimators and uncertainty propagation are shared engineering capabilities, not competing signal authorities.

## Owner-accepted AR04 D11 and AR05 principles

AR04 D11 multiple datasets and scoped import accepted (see [AR04](reviews/VE-AR04.md)). [AR05](reviews/VE-AR05.md): common data engine, semantic identity and versioned naming profile, multi-domain arrays/series, derived signal presets through host scripting with streaming capability checks, metrology/uncertainty and comparison, MDF4-first logged data, selectable workbenches. Detailed schemas/dependencies pending. Prior D11 pending statements superseded.

## Owner-accepted AR06 principles

[AR06](reviews/VE-AR06.md) confirms native SIL, explicit plant boundary, virtual sensors/actuators, deterministic coupling and existing resource/deployment managers. Owner requires standalone model-level engineering as a first-class outcome: offline simulation, model identification, setup studies, uncertainty, downloaded-data analysis and live host computation do not need ECU generation, resource admission or HiL. Optional deployment paths only when operational usage requires them; a model can end as a report, derived channel, reference model, map or study result. On-target variants separately qualify. No automatic promotion or requirement to implement every model in a deployable language/profile beyond the accepted common architecture.

Owner encourages real hardware deployment, processor-load measurement and HiL testing before vehicle use but explicitly does not want universal mandatory HiL as a customer release policy. Recommend project-configurable evidence and release profiles, with explicit NOT_RUN/UNQUALIFIED status and limitations, no implied vehicle authorization. Platform hard-RT resource/timing admission remains mandatory per D08; no bypass of existing VCLP protections, or inference that SIL/HiL alone establishes timing or physical safety. Hardware timing evidence is necessary for the hard-RT claim, but full HiL is not the only evidence method. Applicable project/vehicle safety responsibilities remain with integrator.
