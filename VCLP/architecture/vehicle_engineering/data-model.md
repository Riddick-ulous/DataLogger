# Data and experiment model — proposal

This describes logical entities, not a new approved storage format or Catalog. Use immutable revision and provenance IDs; updates produce new revisions, references resolve exact versions. Canonical serialization/hash rules and unit registry must be reviewed with existing VCLP owners.

| Entity | Key fields |
|---|---|
| VehicleDefinition | ID, revision, mass/inertia, geometry, wheel layout, model composition, coordinate convention |
| VehicleSetup | ID/revision, vehicle ref, typed parameter overrides, bounds, compatibility; not ECU calibration authority |
| ModelDefinition | model/fidelity ID/revision, parameter/state/input/output schemas, source/build hashes, validity and capability |
| ParameterSet / Map | revision, model ref, values or typed array refs, unit, ordered axes, interpolation/out-of-domain policy, license |
| Track | revision, CRS/origin, ordered centerline or racing line, s, curvature, grade, sectors, direction, open/closed flag, source and transformation |
| Driver / Environment | revision, command/controller config, grip, ambient, wind and boundary conditions |
| SolverConfiguration | method, step/tolerance, constraints, initial conditions, seed, maximum iterations |
| Experiment | immutable refs to all above, software/build identity, requested outputs, permissions |
| SimulationRun | run ID, experiment hash, status, result references, timing, events, diagnostics, software/runtime identity |
| MeasurementSessionRef | existing session/catalog identity, immutable source/segment hash or session revision, access rights |
| SignalSeries | source kind + stable quantity identity, unit, axis identity, quality, sample representation and provenance |
| Study | parent experiment, child run IDs, objectives/constraints, optimizer revision, stop reason |
| ValidationRecord | measured/simulation refs, alignment transform, masks, metrics, thresholds, status and evidence |

Time is integer ns at the runtime boundary, declared relative or absolute origin; distance uses m and explicit track revision; lap/sector is index plus distance; frequency in Hz, no implicit conversion between domains. Cross-domain mapping is an explicit versioned transformation (time to distance may be non-monotone, cannot assume inverse). Missing, invalid, discontinuous, extrapolated and resampled samples remain distinguishable. Metadata contains sign/frame and scaling; derived quantity source references trace back to inputs and algorithm. Raw measurements are read-only.

## Storage and interop
Existing MDF recording and reader path stays authoritative for measurements and native capture; Python recorder stays the owner. Simulation results need a typed run manifest and adapter, not fabricated real sessions. Compare MDF-compatible simulation series with sidecar provenance, columnar binary arrays plus manifest, or existing storage extension; choose only after WP4.09/3.04 review. JSON is proposed for reviewable metadata/schema, not large numeric arrays; compare array size, random access, precision, streaming, portability, recovery and existing reader reuse before selection. MAT/CSV/TIR adapters read only rights-cleared inputs; validate shape, units, nesting/schema revision, required fields and unsupported object types. No raw third-party data committed. No inference that file presence proves legal reuse, sample identity or accuracy.

See [data inventory](data-inventory.json) and [draft schema](experiment-schema.json). The schema is a minimum experiment manifest illustration, not an approved API.

## AR04 accepted principles (D11 pending)

See [owner review](reviews/VE-AR04.md). Add hierarchical component definitions, optional asset identities, instance references, assembly configuration, typed parameter descriptors and override/derived dependency resolution to logical model. Preserve distinct source-qualified measured, derived and simulated series. Owner explicitly requires measurement-quality and provenance-aware comparison of alternative determinations of the same physical quantity, automatic error propagation, and sensitivity-driven parameter identification/measurement precision requirements. Example: longitudinal acceleration via IMU, force balance using measured drivetrain and brake torque, or differentiated XYZ trajectory; these are distinct estimates of the same quantity only after matching reference point, frame, gravity/specific-force conventions, filtering/bandwidth, clocks and validity. Do not equate wheel torque divided by radius with net vehicle force without declaring inertia, losses, aerodynamic drag, grade and contact assumptions. XYZ differentiation can amplify noise and introduces time correlation; IMU includes bias, mounting, gravity and rotation corrections. Preserve raw series; each derived series records source IDs/revisions, measurement chain/calibration, algorithm/build, transforms, parameters, uncertainty model, sample quality, validity and effective time/bandwidth. Unknown uncertainty is UNKNOWN, not zero. Distinguish tolerance/specification limits, standard uncertainty, confidence/coverage intervals, stochastic noise, systematic bias, model discrepancy and timing uncertainty. Shared sensors/parameters produce covariance; do not assume independence or count same data twice. Proposed implementation detail: analytical/automatic/finite-difference Jacobians and covariance propagation for locally linear cases; sampling/Monte Carlo for nonlinear or discontinuous cases, using reusable libraries and explicit assumptions. Compare residuals with joint covariance (including cross-covariance), bias, coverage, alignment and uncertainty; no automatic claim of independent validation. Sensitivity studies quantify influence on engineering objectives and solve inverse uncertainty-budget allocation (what parameter/sensor uncertainty is tolerable for a specified lap-time, energy or force-estimation uncertainty), accounting for identifiability and correlations. Exact methods, schemas, thresholds, UI and work-package integration to be reviewed in AR05/07.

## AR04-D11 refinement (owner requirement, proposed contract)

See [AR04 owner review](reviews/VE-AR04.md#d11--multiple-calibration-datasets-and-scoped-import-owner-requirement-detail-proposed). ECU projects require multiple separately maintained datasets and scoped imports that update only explicitly included parameters. Existing Calibration authority, group-consistency, validated configuration/deployment and actual activation history remain authoritative. Details pending acceptance.
