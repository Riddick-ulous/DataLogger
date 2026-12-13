# VE-AR05 — Data engine, result storage and SysInspect

Status: OWNER_ACCEPTED. D01–D12 accepted, with naming, full scripting/live applicability and MDF4-first owner requirements. Review base a8fc17beecc9f2b6c51ddde3eea4a40c482c329c.

| Decision | Status | Principle |
|---|---|---|
| AR05-D01 | OWNER_ACCEPTED | Common acquisition-independent SysInspect data engine, logical contracts and specialized backends; extend WP4.09, no competing engine. |
| AR05-D02 | OWNER_ACCEPTED | Separate signal identity, physical quantity, source and calculation; semantic mapping of units, frames and reference points. Add a consistent versioned McLaren-inspired signal/parameter naming profile, with quantity/unit, component, qualifier and source/processing tokens. |
| AR05-D03 | OWNER_ACCEPTED | Typed multi-domain data model, explicit axes, time/spatial/maps/events/studies/ensembles; no artificial time axes. |
| AR05-D04 | OWNER_ACCEPTED | Reusable derived signal engine with typed dependencies, presets through full scripting, complex mathematics including FFT, offline lap and live telemetry ingest applicability with explicit causal/streaming capability limits; unit checking and uncertainty support. |
| AR05-D05 | OWNER_ACCEPTED | Integrated virtual measurement and physical quantity comparison, available method discovery, explicit assumptions and shared-source dependencies. |
| AR05-D06 | OWNER_ACCEPTED | Shared measurement uncertainty engine, versioned measurement chains/uncertainty descriptors, propagation and covariance; optional nonlinear probabilistic methods. |
| AR05-D07 | OWNER_ACCEPTED | Versioned time, distance, coordinate/domain transformations, type-aware interpolation, quality and synchronization uncertainty; preserve originals. |
| AR05-D08 | OWNER_ACCEPTED | MDF4 first for logged data including simulation/derived recordings where representable; prefer standard MDF features, then interoperable extensions/sidecars, alternative formats only with documented insufficiency and qualification; common result descriptors. |
| AR05-D09 | OWNER_ACCEPTED | Lazy loading, chunk processing, versioned derived-data cache, incremental computation; display decimation separate from numerical analysis. |
| AR05-D10 | OWNER_ACCEPTED | Common comparison/validation framework across measurements/models/setups/calibrations/derived data with synchronization, residuals, statistics and uncertainty. |
| AR05-D11 | OWNER_ACCEPTED | Sensitivity, identifiability and measurement requirements analysis, forward uncertainty and inverse required input precision. |
| AR05-D12 | OWNER_ACCEPTED | Selectable modular SysInspect workbenches (FreeCAD/Ansys-style workflow), shared data/analysis/display services and versioned templates; no competing applications. |

## D02 — Naming profile

Owner wants a consistent signal and parameter naming contract inspired by McLaren-style naming: xDamperFL, gLong, gLongZeroOffset, VxDamperPreOffset, VxDamperFLRawSNFCAN6 (voltage-domain raw front-left damper observation from SensorNodeFront via CAN6). Existing VCLP AR/ICD already permits optional naming_profile and a naming linter, and preserves UUID/source key and historical aliases on rename; no detailed token grammar was found in the inspected canonical documents. Owner-accepted refinement: versioned selectable naming profile and structured token dictionary, default project convention for newly created owned channels/parameters; imported DBC/A2L/MDF names retained as source/alias, no forced rename or identity derivation from name. Distinguish physical quantity prefix and unit token (e.g. x identifies displacement, V identifies voltage representation; gLong may display g while canonical acceleration is m/s²; N numeric/enum token must be disambiguated from newton). Names alone do not define units or identity; Catalog descriptor remains authoritative for type, physical unit, frame, location, source, processing, quality and stable ID. Allow multi-character prefixes, qualifier dictionaries, instance IDs, source aliases and bus mapping; check token order/collisions/case and semantic agreement with metadata. Do not claim exact vendor specification. Initial grammar, vocabulary and examples accepted by owner; complete parser and schema still require implementation and qualification.

Existing evidence (integration head 65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d):
- [VCLP/architecture/text/VCLP_Architekturbaseline_Rev1.6.md](https://github.com/Riddick-ulous/DataLogger/blob/65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d/VCLP/architecture/text/VCLP_Architekturbaseline_Rev1.6.md)
- [VCLP/architecture/text/VCLP_ICD_Rev0.5.md](https://github.com/Riddick-ulous/DataLogger/blob/65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d/VCLP/architecture/text/VCLP_ICD_Rev0.5.md)
- [VCLP/contracts/catalog/README.md](https://github.com/Riddick-ulous/DataLogger/blob/65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d/VCLP/contracts/catalog/README.md)
- [VCLP/contracts/catalog/model.py](https://github.com/Riddick-ulous/DataLogger/blob/65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d/VCLP/contracts/catalog/model.py)
- [VCLP/core/catalog/README.md](https://github.com/Riddick-ulous/DataLogger/blob/65faf36f7046e74c68865ada0c3c2b2a8e7d3d6d/VCLP/core/catalog/README.md)

## D04 — Derived signals, scripting and streaming

Owner requires a continuum from presets with parameter/signal selection through expressions and full scripting for complex math/FFT, reusable for downloaded laps and telemetry ingest when supported. Proposed implementation: versioned computation definitions with explicit bindings, required units, dependencies, parameters, inputs/outputs, state and lifecycle; batch and streaming execution profiles over same semantics where mathematically equivalent. Declare causal/noncausal, window size/overlap, warm-up, sample/time alignment, buffering/latency, missing/gap/rejoin/reset, uncertainty and resource budgets. Live streaming supports causal filters and windowed FFT with declared latency, not future-dependent zero-phase/full-run operations unless explicitly delayed or offline-only. Host telemetry derived computations are isolated from vehicle RT; optional on-ECU execution requires native bounded implementation and existing deployment/resource admission, never arbitrary scripts in hard RT. Full scripting may use existing Python ecosystem behind controlled host worker boundary, dependency/license lock, resource/permissions isolation, cancellation; untrusted scripts not auto-executed from imported workspaces. Specific language/runtime and API are proposed, not selected.

## D08 — MDF4-first logged data

Owner requires MDF4 for logged data as far as feasible. Order: (1) existing standard-compliant MDF4 for real/native recordings and representable simulated/derived series, including explicit axes and source semantics where supported; (2) standard MDF groups/events/attachments and documented versioned sidecars/compatible extensions for additional semantics, verified with independent readers; (3) alternative established format only after representative evidence that MDF4 or compatible extensions cannot plausibly meet semantic/performance/interoperability needs. No artificial time series, fake measurement session or incompatible modification to MDF binary specification. Separate non-log component/parameter/configuration artifacts remain under AR04 hybrid repository. Physical format/version, multidimensional capabilities, streaming/partial read, writer/reader compatibility and round-trip tests remain pending with WP4.09/3.04. Existing recorder unchanged.

## D12 — Workbench selection

Use existing workspace/display components in selectable domain workbenches, with a shared project/session/run context and reusable bindings. No duplication of acquisition, data or calibration authority. Exact navigation/UI and scripting interfaces remain implementation questions.

No product code, dependency or storage format admission. Next AR06 native SIL and RT. Parent ADRs and VE-WP00 remain open.

## Accepted initial naming profile

`[Representation][Quantity][Component][Location][Processing][Source][Transport]` — optional applicable tokens.

| Token | Meaning | Typical unit |
|---|---|---|
| x | displacement/position | m, mm |
| v | velocity | m/s |
| a | acceleration | m/s² |
| g | acceleration relative to standard gravity | g |
| F | force | N |
| M | moment | Nm |
| p | pressure | Pa, bar |
| T | temperature | K, °C |
| V | voltage | V |
| I | current | A |
| P | power | W |
| E | energy | J, Wh |
| n | rotational speed | rpm |
| omega | angular velocity | rad/s |
| r | ratio | dimensionless |
| N | numeric index/counter/enum | dimensionless |
| b | binary state | Boolean |

| Processing token | Meaning |
|---|---|
| Raw | unprocessed at defined source boundary |
| PreOffset | offset before physical conversion |
| PostOffset | offset after physical conversion |
| ZeroOffset | zero-point offset |
| Gain | scale factor |
| Filt | filtered |
| Calc | calculated |
| Est | estimated |
| Model | modeled |
| Ref | reference |
| Req | requested |
| Lim | limit |
| Act | actual or feedback |
| Err | error/deviation |
| Valid | validity |

Examples: `xDamperFL`, `vDamperFL`, `FDamperFL`, `gLong`, `gLongZeroOffset`, `VxDamperPreOffset`, `VxDamperFLRawSNFCAN6`, `xDamperFLFilt`, `xDamperFLCalc`, `xDamperFLModel`, `MxDriveRL`, `xWheelFLCalc`.

Accepted initial token vocabulary and examples, not exhaustive or a vendor standard. Catalog remains authoritative for exact unit/representation/type/frame/source and stable UUID. CAN6 illustrative logical source label, not a new physical CAN port requirement. Project namespace, alias/source preservation and configurable lint profile retained. Exact parsing, axis and component dictionary, collision rules and schema/implementation still to qualify.
