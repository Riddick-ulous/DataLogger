# VE-AR04 — Vehicle definition, parameter and setup management

Status: PARTIAL_OWNER_ACCEPTANCE. D01–D10 and D12 accepted. D11 not explicitly addressed, remains pending. Review base 3401c8ef380292ec20d7305d53f3b871733d7fe0.

| Decision | Status | Principle |
|---|---|---|
| AR04-D01 | OWNER_ACCEPTED | Central hierarchical vehicle definition with versioned component references. |
| AR04-D02 | OWNER_ACCEPTED | Reusable component library with versioned definitions, optional physical assets and assembly instances. |
| AR04-D03 | OWNER_ACCEPTED | Separate vehicle definition, assembly configuration and setup; versioned typed setup overrides. |
| AR04-D04 | OWNER_ACCEPTED | Explicit parameter resolution layers, override precedence and allowable changes; immutable resolved snapshot. |
| AR04-D05 | OWNER_ACCEPTED | Typed parameters with physical meaning, canonical/display units, ranges and model compatibility. |
| AR04-D06 | OWNER_ACCEPTED | Hierarchical reference frames with transformations, units, signs and reference points; reuse FL06 convention. |
| AR04-D07 | OWNER_ACCEPTED | Typed N-dimensional map descriptor, backend variants and qualified RT map reduction; reuse FL07 where compatible. |
| AR04-D08 | OWNER_ACCEPTED | Primary/derived parameter distinction, dependency tracking, invalidation and recomputation before release. |
| AR04-D09 | OWNER_ACCEPTED | Immutable parameter/setup revisions with compare/history/provenance; identification creates new revisions. Extend provenance and uncertainty to measured and derived data, including out-of-box alternative physical estimation and comparison workflows with automatic error propagation. |
| AR04-D10 | OWNER_ACCEPTED | Optional versioned uncertainty, tolerances, distributions and correlations; sensitivity analysis and inverse measurement/parameter precision requirements for performance-model fitness. |
| AR04-D11 | PENDING_CONFIRMATION | Separate engineering parameter management from existing VCLP Calibration authority; qualified versioned bidirectional adapters. |
| AR04-D12 | OWNER_ACCEPTED | Hybrid repository of readable versioned metadata and referenced numerical artifacts; established formats, representative tests before physical format selection. |

## D09–D10 — Measurement quality, uncertainty and sensitivity

Owner explicitly requires measurement-quality and provenance-aware comparison of alternative determinations of the same physical quantity, automatic error propagation, and sensitivity-driven parameter identification/measurement precision requirements. Example: longitudinal acceleration via IMU, force balance using measured drivetrain and brake torque, or differentiated XYZ trajectory; these are distinct estimates of the same quantity only after matching reference point, frame, gravity/specific-force conventions, filtering/bandwidth, clocks and validity. Do not equate wheel torque divided by radius with net vehicle force without declaring inertia, losses, aerodynamic drag, grade and contact assumptions. XYZ differentiation can amplify noise and introduces time correlation; IMU includes bias, mounting, gravity and rotation corrections. Preserve raw series; each derived series records source IDs/revisions, measurement chain/calibration, algorithm/build, transforms, parameters, uncertainty model, sample quality, validity and effective time/bandwidth. Unknown uncertainty is UNKNOWN, not zero. Distinguish tolerance/specification limits, standard uncertainty, confidence/coverage intervals, stochastic noise, systematic bias, model discrepancy and timing uncertainty. Shared sensors/parameters produce covariance; do not assume independence or count same data twice. Proposed implementation detail: analytical/automatic/finite-difference Jacobians and covariance propagation for locally linear cases; sampling/Monte Carlo for nonlinear or discontinuous cases, using reusable libraries and explicit assumptions. Compare residuals with joint covariance (including cross-covariance), bias, coverage, alignment and uncertainty; no automatic claim of independent validation. Sensitivity studies quantify influence on engineering objectives and solve inverse uncertainty-budget allocation (what parameter/sensor uncertainty is tolerable for a specified lap-time, energy or force-estimation uncertainty), accounting for identifiability and correlations. Exact methods, schemas, thresholds, UI and work-package integration to be reviewed in AR05/07.

## Boundaries

The existing VCLP Calibration authority remains unchanged. D11 adapter proposal awaits explicit owner acceptance. No physical format, dependency, calibration metadata schema, uncertainty algorithm or acceptance threshold released. No product implementation. AR05 can be reviewed provisionally while D11 is pending; final Rev 1.0 gate remains open.
