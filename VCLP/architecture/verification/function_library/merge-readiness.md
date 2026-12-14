# FL08 Integration Review

## Integration Sprint 01 · 2026-12-14

**Host qualification passed. Ready for Development Review.** The full pinned run tested `00a7064555c0c67c2a7c546457dd1a0843779bf2`. The merge retains central `88ed3b2449d41d2a5d8a48fdf7a9fc03800eb8bb`, the original integration `0ab9dce5cb29b9aa64de23a1c3b3139e328c4ac2`, the parallel hardware history and all 81 reviewed source blobs from frozen FL01–FL07 `a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493`. The seven historical library evidence files also match the frozen revision.

| Check | Sprint result |
|---|---|
| Published FL01–FL07 runner | **PASS**, 53 of 53 on GNU 14.2 Release, including resource benchmarks. NumPy 2.3.5 and SciPy 1.17.0 ran in the separate Function Library environment. |
| Central host regression | **PASS**, 26 of 26 CTest cases with the optional library, including both link probes and all three REG-16 paths. A separate library-disabled build passed 21 of 21. |
| Service regressions and Qt | **PASS**, 163 test executions across 15 suites, including 34 Engineering tests with PySide6 Essentials and Shiboken 6.8.3. No skips. MDF/XCP ran with NumPy 2.5.5, asammdf 8.8.35 and mdfreader 4.8.1. |
| REG16.native_prefix and REG16.authorized_capture | **PASS** for the native application through Capture, including the authorized Dataset activation and rollback. |
| REG16.connected_mdf | **PASS**. The independent reader verified 35 samples from 13 native commits, three calibration checkpoints and 33 committed segments. It compared scalar bits, provenance, calibration events and revisions. |
| Resource manifest and admission | **PASS**. The exact-fit declaration was admitted; state, workspace and CPU overloads were rejected. Physical execution time remains unknown. |
| Plan, policy and structured specifications | **PASS**, including the C, C++ and Rust LP64 candidate layout. |
| XCPlite reproducibility | **PASS**. The exporter recovered the approved mixed line endings from a normalized checkout and verified the qualified patch hash before applying it. The rebuilt shared library repeated the existing qualified SHA-256. |

The original selective REG-14 run reproduced all five zero-valid-sample Dynamics generations and 92 missing or invalid Energy observations. Native snapshot reads compared the source generation with the reader's application generation. The host correction is isolated in `ae8f359ef74f500b17bfca082f123aa33442360e`. The fixture now binds each affected input to its admitted source generation and invalidates the slot at a producer transition. No Application ABI or wire change was needed.

The connected rerun checked native values and quality after each successful replacement and rollback, then independently read all 483 sampled rows. Dynamics recorded 10, 5, 16, 1 and 58 valid samples across generations 2, 3, 5, 6 and 7 respectively, with zero missing in those generations. Energy recorded 115 valid and six invalid rows. The remaining invalid rows correspond to startup, deployment cutovers and the injected failure. Both runs retained the logical 60/60-second trigger window with zero Capture loss. The queue peaks of three windows on the baseline and four on the integrated run are host scheduling observations. REG-14 remains **PARTIAL** because this scenario uses sparse logical-time recording.

Run the combined qualification with `ci/run_fl08.py` as documented in [CI reproduction instructions](../../../ci/README.md). The [machine-readable Sprint evidence](fl08-integration-qualification.json) records the commands, toolchains, dependency versions, case outcomes, hashes, native transitions and artifact checks.

Development Review approval is required before merge. This sprint leaves Windows/MSVC and target ARM execution untested. Physical G4, WCET, CAN and storage qualification remain open. R05 remains closed and Python remains the default recorder.

## Historical partial qualification

**Not merge-ready.** Reviewed FL01–FL07 algorithms are frozen at `a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493`. This branch preserves the original integration and library histories. The latest imported integration revision is `3f69fefaf1a362a4af1eee985a09e1e8f8d72c0c`; its changes were limited to two hardware documents. No update to main or vclp-development is authorized by this report.

| Deliverable | Outcome | Evidence / limitation |
|---|---|---|
| Controlled branch integration | PASS | Both parent histories, all 81 reviewed source blobs and seven historical evidence files preserved. |
| Optional central CMake module | PASS (isolated parent only) | Default and disabled no-library-build behavior, opt-in C11/C++20 linking, and native and authorized Capture fixtures. No ABI or toolchain-pin changes. |
| Full pinned root build | BLOCKED | No full checkout and incompatible installed CMake 3.31.6, Ninja 1.12.1 and Python 3.13.5. |
| Published standalone runner | PASS | GCC 14.2, Clang 17, both Release and ASan/UBSan: 53 tests per build, 212/212. |
| Existing ABI reference | PASS (isolated direct builds) | GCC and Clang Release LP64 layouts identical. |
| Native REG-16 prefix | PASS (partial path) | Actual Signal Store → Task Snapshot → C11 UserApp → Function Library → native publication → Capture. Four configurations, identical captured observations. |
| Authorized Dataset → native Capture | PASS (isolated host) | Actual LocalCalibration, canonical dataset digests, denial, abort, activation boundary, rollback, recovery and 35 native rows across 13 commits. Four compiler/sanitizer configurations give byte-identical evidence. |
| Connected MDF REG-16 | BLOCKED | Opt-in test definition uses existing SegmentWriter and mdfreader; live callback audit, syntax and dependency rejection verified. Positive MDF serialization/readback not executed. |
| Resource manifest / WP1.10 | PASS (host example) | All design contracts, host sizes, stack frames, imports, benchmark summaries; exact budget, state/workspace/CPU rejection cases. |
| Function reference | PASS | 305 declarations in nine families, including C signatures, profiles and links to units/domain/lifecycle contracts and executable examples. |
| WP5.06 handoff | PREPARED | Existing binding IDs, units, task budgets preserved; missing model inputs listed. No competing app changes. |
| Plan/policy and full repo regression | BLOCKED | Full checkout and pinned root toolchain unavailable. No current pass claim. |
| Qt, Windows/MSVC, ARM | BLOCKED | Suitable pinned dependencies/toolchains unavailable. |
| Physical qualification / G4 | NOT_RUN | No target stack, WCET, interference or hardware measurements. |

## Reproduce on a provisioned checkout

From VCLP, use the existing pinned host environment and commands in `ci/README.md`. Run the original plan/policy validators and full host runner, enabling `VCLP_FN_BUILD_TESTS`, `VCLP_FN_LINK_PROBES`, and `VCLP_FN_REG16_NATIVE_PREFIX` for the additional integration tests. Run the existing service and engineering suites, including the two previously skipped Qt cases with pinned PySide6. The isolated standalone runner remains usable without the parent build. Run `python ci/check_function_library_admission.py` and regenerate/check the function reference with the pinned environment.

The authorized Capture fixture now executes LocalCalibration with canonical Dataset digests and verifies the activation/rollback boundaries. The opt-in connected MDF fixture submits actual native observations and typed calibration events to the existing SegmentWriter during dispatch and is designed to independently compare all scalar bits, provenance fields, event payloads, and checkpoints using mdfreader. Its positive path is NOT_RUN because pinned dependencies are unavailable; the dependency gate was executed and correctly blocked. The Python recorder remains authoritative; R05 stays closed. No Application ABI, Runtime, SIL, hardware or recorder changes are required or claimed.

## Merge blockers

1. Full pinned VCLP build, plan/policy and complete regression must pass.
2. Connected MDF REG-16 must pass; preserve original values, quality, commit identity, exact timestamps and active revision across the activation boundary.
3. Review any subsequently advanced integration branch before merge; no force push.
4. Integration Review approval. Physical G4 remains a separate hardware qualification gate and is not required for independent host completion.

See [host-summary.json](host-summary.json), [resource-manifest.json](resource-manifest.json), [function-reference.json](function-reference.json) and [reference-vehicle-handoff.json](reference-vehicle-handoff.json). The full local execution archive is identified by its SHA-256 in the host summary. No historical test counts are represented as newly executed full regression.

## Additional connected fixture qualification

See [reg16-qualification-summary.json](reg16-qualification-summary.json) for the actual four compiler runs, source hashes and blocked MDF/central preflight. Use the existing pinned host environment. From VCLP, with the exact `ci/requirements.txt` and `ci/mdf-poc-requirements.txt` installed in the appropriate pinned environment, configure the existing host preset with `-DVCLP_FN_BUILD_TESTS=ON -DVCLP_FN_LINK_PROBES=ON -DVCLP_FN_REG16_NATIVE_PREFIX=ON -DVCLP_FN_REG16_MDF=ON`, build and run the host preset CTest. Set `VCLP_PYTHON` to that environment's Python executable as required by the existing preset. The MDF fixture writes `build/host/reg16-mdf.json` and retains a unique session directory on success. A requested MDF test with mismatched dependency versions returns nonzero and writes BLOCKED, not PASS or SKIP. Run the existing independent service and engineering runners separately as specified in their CI documentation. Do not remove the pinned version checks.
