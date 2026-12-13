# SysInspect engineering workbench — proposal

Extend the existing Qt/Python workspace, display and shared data/analysis services rather than build another GUI. WP4.09 owns acquisition-independent data access and channel/series handling; WP4.10 owns analysis/display workflow. Coordinate with WP4.08 for live source acquisition and WP3.04 for recorder integration. The vehicle domain service supplies typed track, setup, model, solver, study and validation contracts, never assumes GUI handles or changes the application ABI.

| Workbench | User interaction | Domain output |
|---|---|---|
| Track | select measured trajectory, preview alignment, edit segments/sectors, mark open/closed | versioned track, projection diagnostics |
| Vehicle/setup | inspect immutable baseline and compare variants; units/limits/rights visible | resolved setup and diff |
| Model diagnostics | compare curves, validity, source and fidelity | typed series; independent reference/test linkage |
| Lap prediction | select track/setup/solver, run/cancel, inspect limits | spatial profile, lap and sector metrics, quality |
| Dynamic/replay | actual time-series and event views, synchronized cursor | plant/native run references |
| Energy | SOC, energy, losses, thermal and constraints | derived series with balances and model revision |
| Studies | parameter sweep, Pareto/constraint plots, reproducible run selection | study and child experiment revisions |
| Validation | measured vs simulation overlay, alignment, residuals, masks | validation evidence and metrics |

Display identity is source-qualified; compare different sources without merging signal authority. Use a selection/context service for track revision, distance/time cursor, selected run, setup and channels. Decimation must not alter numerical analysis (display reduction separate from metric input). Long-running solvers execute outside GUI thread with progress/cancellation and immutable result publication. Failures are visible. For offline data use existing reader and transforms; for native SIL use actual capture and existing MDF reader. Do not require acquisition when opening an offline simulation result.

First vertical slice: rights-cleared track and setup fixture + existing reader with rights-cleared test measurement -> explicit projection -> qualified historical aero/load primitives and spatial solver -> typed result manifest/adapter -> reused plot/cursor/workspace -> residual and run provenance. Synthetic analytic fixture is V1/V2 software verification only, never V3 historical or V4 new physical validation, and never synthetic ECU output. Actual measurement holdout separately. No live or RT dependency for this slice except explicitly reused contracts. See [plan](implementation-plan.json).
