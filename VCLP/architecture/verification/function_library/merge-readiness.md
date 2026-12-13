# FL08 Integration Review — partial qualification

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
