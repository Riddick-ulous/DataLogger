# Reuse and consolidation — proposed

| Asset | Decision | Qualification |
|---|---|---|
| Acquisition, Capture, Python MDF, Session Library, Catalog, Calibration, Native Runtime, Virtual ECU, Virtual CAN | Direct Reuse / Reuse with Adapter | Preserve existing owner and ICD; extend only approved interfaces |
| SysInspect Data Engine, Workspace, Display, cursor, export | Reuse with Adapter | Add typed result sources and domain-aware analysis under WP4.09/10 |
| FL01–FL07 | Direct Reuse after admission | Frozen source; FL08 separate, no unqualified integration |
| LTS spatial solver | Refactoring + Porting | Legacy equivalence first; separate corrected behavior |
| MF5.2 and wheel load, aero, steering, powertrain | Porting + Consolidation | No coefficient redistribution, independent equations and invariants |
| Battery helper and inlined solver path | Consolidation | Explicit topology and signed power/energy; helper not automatically canonical |
| SLX | Historical Reference Only | Incomplete wiring; no MathWorks runtime required |
| GUI callbacks, track generation, replay, setup | Extract / Refactoring | Domain logic not GUI; callback coverage open |
| MAT/TIR/CSV datasets | Blocked pending rights clarification / Reuse with Adapter | Import schemas; no data copied |
| Historical DataLogger / ClusterManager | Reuse with Adapter or Historical Reference Only | Existing engineering-reuse-assessment is controlling first-party review |
| Dynamic plant, validation, optimization | New Development on existing infrastructure | No parallel runtime or competing measurement architecture |

See [historical review](historical/technical-inventory-rev0.1.md) §21 and [capability matrix](capability-matrix.json) for row-level decisions.
