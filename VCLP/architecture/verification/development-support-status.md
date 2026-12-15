# Development Support — isolated qualification status

Base: 732e1794c3ba795148841adc1a26a1762ca47123. Branch: vclp-development-support.
No central status or historical evidence changed.

## DS01a — WP5.02 runner evidence validation

Read-only validator for the existing runner v1 report and original manifest.
Run from VCLP: python ci/validate_runner_evidence.py REPORT --manifest MANIFEST --expected-commit SHA.
Exit 0 means consistent evidence, not product qualification. Exit 2 means invalid evidence.
Checks exact expected revision string, manifest digest, case identity, command, seed, status,
exit codes, aggregate counts and actual artifact hashes; current HiL runner remains blocked.
No Git commit existence or artifact provenance attestation is implied.

Local test: python -m unittest discover -s tests/infrastructure -p test_runner_evidence_validation.py -v
Python 3.13.5, Linux x86_64/glibc 2.41; exit 0; 13 passed, 0 failed, 0 skipped (20.722 s).
Tested pinned runner blob 131d02b1c39b7f5efe2607ff17d01dbdf9ad7c01 plus the two new files.
Actual subprocess cases executed; only runner revision lookup mocked.
Source SHA-256:
- ci/validate_runner_evidence.py: dacc8afb76744060b16d3fd03e255dee992429048367e31b86d5df79b36d0bef
- tests/infrastructure/test_runner_evidence_validation.py: 8bc53e17992c3d21cb9eaa05f7449a6ad0ad1116b3380036cd8daaca2b66597b

Scope: isolated tool tests only; full pinned host regression, plan validator, target and physical tests NOT_RUN.
Container GitHub DNS unavailable; connector used for pinned file retrieval and publication.
Historical SN01/FL08/host-build report adapters remain pending. No new acceptance decision.

## Queue

DS01b host-build JUnit consistency; DS02 deterministic typed CAN fixtures; DS03 DBC golden
vectors; DS04 existing session integrity negative tests; DS05 deployment negative tests;
DS06 layout fixtures; DS07 offline bench preparation; DS08 existing CI entry points.
Root GitHub Actions workflow changes outside VCLP scope; no runner activation or permissions changes.

## DS02a — deterministic CAN fixture generator

Existing typed CanFrame/DLC table and host CLI can-frame / 117-byte native FIFO contracts.
146 synthetic rows: classic DLC0–8 and FD DLC0–15, both IDE values, all FD BRS/ESI
combinations, four buses, ID boundaries, deterministic payloads and raw FIFO receive/source
timestamps with four-bus bursts and a three-row gap. CLI assigns its own sequence and time.
From VCLP: python tests/support/can_fixture.py --format cli-jsonl > frames.jsonl
or python tests/support/can_fixture.py --format raw-fifo > frames.bin (binary-safe shell).
Seed 42: raw FIFO SHA-256 830e6525068e1e17fa2ea8bce22bc3cbbad1fa801ff40716984cf47b5333593f;
CLI JSONL SHA-256 5184853a34c98c42ba8dc5accefbb3a38d796d42d285036f29faba3f7bfdf15e.

Test: python -m unittest discover -s tests/support -p test_can_fixture.py -v
Python 3.13.5 Linux x86_64/glibc 2.41; exit 0; 7 passed, 0 failed, 0 skipped (1.812 s).
Pinned core/can/frame.py blob 835cc5da543690757d1bf9c65417b30f5fc4e4c9 materialized and matched.
Tested new source SHA-256 f0687549e72f193747596c03dea81f0f61a1e012fb56c096402f30c7f45cd0b4;
test SHA-256 bd38dd88010a9691cfea4cc74a25a30a859fe859089abf84562928df3dc32cc0.
Native FIFO layout checked against pinned host_raw_can.hpp / raw_can.cpp byte offsets.
Generator subprocesses executed; actual engineering CLI ingress, native MDF writer, independent
MDF readback, physical timing/loads and hardware transmission NOT_RUN. R05 remains closed.

## DS03a — DBC fixture and compiler regression vectors

Independent mixed Intel/signed and Motorola/unsigned mux branches plus shared
scaled field; extended 64-byte FD TX fixture exercises the last two payload bytes.
Checks literal expected bytes at signed/unsigned bounds and offsets, RX route metadata,
and explicit rejection of unsupported FD RX, noncanonical DLC, invalid mux,
overlap, crossing payload boundary, noninvertible factor, inverted range and invalid values.
No parser, compiler, RX route or GUI production changes.

Test: python -m unittest discover -s tests/support -p test_dbc_fixture.py -v
Python 3.13.5 Linux x86_64/glibc 2.41; exit 0; 7 passed, 0 failed, 0 skipped (0.002 s).
Pinned dependencies matched Git blobs dbc_rx.py 703daa0623d173b78eb875665392e2347a5ae0c8,
dbc_tx.py 20d942e4c78039e41c5e1675e9d4919c55686ed1 and frame.py 835cc5da543690757d1bf9c65417b30f5fc4e4c9.
Fixture SHA-256 fee6196f2deb44c8cdb3102138fe35c02a2a033a9dc67118500e5a39883022f2;
test SHA-256 aa1b083630c005eea3d56050da640ef0e475b46df4040dc96550eb90923e3d2a.
Native C++ RX execution, scheduler and target CAN admission NOT_RUN. AC-1.11-01 not closed.

## DS05a — deployment admission negative tests

Tests existing ICD-09 manifest parser and local ComponentStaging; duplicate nested
JSON keys, invalid ABI types/ranges, missing/noncanonical Catalog references,
invalid groups, input bounds, incomplete/corrupt staging, restart from rejected bytes,
idempotent chunks, conflicting chunks, corrupted verified file and unadmitted paths.
Actual POSIX filesystem sync, byte writes, and readback. Authentication and resource
providers intentionally supplied as permissive test hooks; no security policy qualification.

Test: python -m unittest discover -s tests/support -p test_deployment_negative.py -v
Python 3.13.5 Linux x86_64/glibc 2.41; exit 0; 8 passed, 0 failed, 0 skipped (0.014 s).
Pinned dependencies matched Git blobs manifest.py a37e816e1238229ee2d324220f98e8a226068a88,
staging.py ffce9080340f56106872c0a11a04e0bf3a2b310e.
Test SHA-256 0270850c699656fd656a3b086945fc6ac425ed5f9e3ad10b514fad2f3bf1c502.
No deployment production or Project Builder changes. Not a complete REG-09/10, SC-B01
or AC-3.12-01 qualification. Target deployment and active generation readback NOT_RUN.

DS04 inspector assessment: services/session/library.py open_session and scan_probe_session
already own manifest/hash/gap/retention semantics. Both import the MDF PoC transitively;
asammdf and mdfreader are absent in the execution container. Defer real MDF-dependent
tests rather than substituting a fake reader or changing the production import graph.

## DS01b — host build/JUnit evidence validator

Read-only adapter for ci/run_host.py reports. Recomputes the archived JUnit
summary using the existing summarize_junit, verifies actual SHA-256 artifacts,
commit reference, target, toolchain presence, command order, exit codes and outcome.
Rejects a host-pass claim with zero passing tests, even if the producer allowed all skipped.
Preserves dirty-tree information and fail/skip results. No target qualification is inferred.
From VCLP: python ci/validate_host_evidence.py REPORT --artifact-root VCLP_ROOT --expected-commit SHA
The artifact root must preserve the relative paths in the report.

Test: python -m unittest discover -s tests/infrastructure -p test_host_evidence_validation.py -v
Python 3.13.5 Linux x86_64/glibc 2.41; exit 0; 9 passed, 0 failed, 0 skipped (0.013 s).
Pinned ci/run_host.py Git blob 3fb92c4e8385ef3f9d9387616e57e33f665f9b45 matched;
DS01a helper already published. Source SHA-256 12f47e1a0b376c7dd94ba7372d8142a2c7e62a4cc129f71dbd7c43ba996fc311;
test SHA-256 9f2ab097dd0e95b998cc98ac89dc3471f0ab7f4d8b03d43ed015b619dea9e062.
Synthetic reports and real XML/hash checks, no actual host CMake/CTest execution.
Historical SN01/FL08 summary format adapters and independent commit existence verification pending.

## Consolidated support regression — 2026-12-15

Tested code revision: c6f0555110453b0f79c6e27da0454bde5d4a0914. Materialized partial tree with verified
Git blob identities for pinned dependencies and all nine added code/fixture/test files.
Python 3.13.5, Linux x86_64/glibc 2.41. From VCLP:

- python -m unittest discover -s tests/infrastructure -p 'test_*evidence*.py' -v
  Exit 0; 22 passed, 0 failed, 0 skipped; 21.980 s.
  Output SHA-256 afae6eb36e4a9aaac571cd9d1007a44c5ad6e0adb661376958af2bdde0c66b7e.
- python -m unittest discover -s tests/support -p 'test_*.py' -v
  Exit 0; 22 passed, 0 failed, 0 skipped; 1.655 s.
  Output SHA-256 4a846bc091f95fb0e0806bbf7204f3050914a626f51c04706ba2a1f645f339c0.

44 distinct new tests passed. These are isolated support tests, not the full
VCLP regression, pinned host build, acceptance matrix, or target qualification.
Full checkout blocked by GitHub DNS from the local execution container; plan validator
NOT_RUN. MDF and dashboard integration NOT_RUN (asammdf, mdfreader, PySide6 unavailable).
Physical bench NOT_RUN. No historical qualification upgraded.

GitHub compare at code revision: central HEAD unchanged at 732e1794c3ba795148841adc1a26a1762ca47123;
5 ahead, 0 behind, ten added files only, no deletions. Function Library development and integration
branches had no ahead changes relative to central; vehicle engineering had 54 changed files
on its ahead side and no overlap with this worker's paths. No merge performed.

Next: DS04 use authoritative session inspector with pinned MDF dependencies; DS06 layout
fixtures against existing widgets; DS07 bench report preparation without hardware claims;
DS01c historical summary adapters and commit existence checks; DS08 support regression CI
entry point/definition for review. Actual GitHub workflow activation requires root scope
authorization; do not enable paid runners, change permissions or secrets.

## Sprint 02 — DS08a standalone regression (first increment)

Base 9b920326a1199b357c16c9465017394dbe6492b5; central still 732e1794c3ba795148841adc1a26a1762ca47123.
Run from VCLP: python ci/run_support.py --out /new/evidence/directory
The runner discovers evidence and support suites with unittest result objects, detects zero
tests, records exact argv, durations, exit codes, test counts, source hashes and hashed logs.
A partial materialization cannot return overall PASS. No complete VCLP qualification.
Local Python 3.13.5 Linux x86_64/glibc 2.41:
python -m unittest discover -s tests/support -p test_support_runner.py -v:
6 passed, 0 failed/skipped, exit 0 (2.275 s).
python ci/run_support.py --out /tmp/vclp2/second --declared-base 9b920326a1199b357c16c9465017394dbe6492b5:
8 observed PASS (6 new plus 2 existing evidence parsing), 0 fail/skip; overall BLOCKED,
exit 2 due to incomplete checkout; pinned Python 3.12.14 regression NOT_RUN.
Pinned run_host.py and test_evidence.py blobs matched.
Report SHA-256 a6765cef9899374f0aba8120427d81cecd3bd8745a7143bba2ebd815b75971b3.
Evidence log SHA-256 dbdfac5663b8f4a24d40870534bc511bdf4510b99dcff00a318566bed5885a26 (0.973251 s);
support log SHA-256 c5ca4a3458a1b4bdac9b49bdb9efbe679839b89c4f84b297da5ac90631e9ed15 (3.093020 s).
DS-R01 central integration remains next. Full plan/host regression NOT_RUN.

## DS08a — DS-R01 central runner integration

Register tests/support in ci/run_fl08.py's existing SUITES; preserve infrastructure discovery.
Reject zero-test/missing outer summaries and skipped outer suites without mistaking nested
test-runner fixture logs for the qualification result. No frozen FL or acceptance changes.
Original runner materialized at blob b5734db6a8ed509e8b9a021ab4b0e45513c542f4.
Local Python 3.13.5: python -m py_compile ci/run_fl08.py (exit 0);
python -m unittest discover -s tests/support -p test_fl08_support.py -v:
2 passed, 0 failed/skipped, exit 0 (0.003 s).
DS-R01 source-level fix implemented and tested; full pinned FL08 entry-point execution NOT_RUN.

## DS02b — offline streaming CAN profiles

Profiles basic, four-bus (146 modes per bus), burst-gap, FD boundary, scalable long.
Reuse original DS02a CanFrame/ROW and CLI/RAW FIFO adapters. Expected JSONL and
per-bus count/hash summary; timestamps, gaps and payloads are synthetic. CLI adapter
cannot inject sequence/time; no hardware transmission or physical bus load claim.
Pinned dependencies matched Git blob IDs 835cc5da543690757d1bf9c65417b30f5fc4e4c9
(core/can/frame.py), 50244b162dc38991dd39f6fa1f694c08eb488a0d (can_fixture.py).
Local Python 3.13.5: python -m unittest discover -s tests/support -p test_can_profiles.py -v:
7 passed, 0 failed/skipped, exit 0 (0.027 s).
python tests/support/can_profiles.py long --count 100000 --format summary: 100000 rows,
25000 per bus, SHA-256 b3a06d857fb8d63539cfd6635bc02d40c17f42a6c4cc90e91ea3df930a876516.

## DS07a — offline SN01 bench analysis, synthetic qualification only

Compare exact frame multisets by bus/ID/DLC/flags/payload; report unmatched expected
and observed counts separately (not a proof of physical drops vs corruption).
Track explicit sequence scope, boot, epoch, gaps, wrap, duplicate/backward events.
Raw counter wraps are candidates under half-range assumption. Scheduler period/error
stats are separated by task and boot/epoch/domain context. RX-end-to-local/remote
availability stats require explicitly compatible clock evidence; 500000 ns reference
threshold only, no G2/G4 or WCET claim. JSONL external adapter requires explicit
stream and compatible-clock declaration; actual hardware export binding pending.
Native 117-byte FIFO adapter admitted only for synthetic input.
Local Python 3.13.5: python -m unittest discover -s tests/support -p test_bench_analysis.py -v:
9 passed, 0 failed/skipped, exit 0 (0.008 s).
CLI synthetic burst-gap roundtrip: expected=64, observed=64, 16 per bus,
3 intentional sequence gaps and 3 reported lost_before; exact multiset match.
Report SHA-256 7ef88462317d0dfd70bd00fdd4be2ec8bcda8df42f9a412d259bb8d10a8cd8d9.
No CAN transmission, actual scheduler measurements, remote clocks, physical
User Store data, WCET or gate qualification performed. Memory scales with distinct
frame keys in analysis; generation remains streaming.

## DS09a — read-only prepared bundle inspector

Use existing engineering.common.deployment_review.read_manifest and authoritative
DeploymentManifest.references; inspect digest-named immutable files without staging,
activation or an alternative parser. Report manifest, project, variant, deployment,
hardware, ABI, component and Catalog/Dataset/Logging/Resource references; detect
missing, corrupt and unsafe files. Catalog is reference-only if not transferred
by the profile; --require-catalog additionally requires its local bytes.
Resource availability means verified bytes only, not resource admission.
Pinned manifest.py and deployment_review.py blobs matched.
Local Python 3.13.5: python -m unittest discover -s tests/support -p test_bundle_inspection.py -v:
5 passed, 0 failed/skipped, exit 0 (0.022 s). No writes during inspection.

### DS05b — configuration negative tests

Seven isolated tests PASS (Python 3.13.5, Linux, exit 0, 0.024 s): `python -m unittest discover -s tests/support -p test_configuration_negative.py -v`. Existing Catalog, LoggingTable, resource admission and LocalDeployment APIs exercised; duplicate identity/source, invalid types/rates, stale handles/generations, missing/invalid selections, rate/channel/CPU/resource rejection, corrupt JSON. Logging diagnostics profile is a minimal explicitly patched synthetic fixture; native deployment runtime is mocked; physical timing UNKNOWN. No Project Builder production changes. Tested blob `09be6f892dc18166d5ad9ab15974772574a78825`.

### DS06a — dashboard fixtures

Five isolated tests PASS (Python 3.13.5, exit 0, 0.009 s): `python -m unittest discover -s tests/support -p test_dashboard_fixtures.py -v`. Existing Workspace/DisplayConfig schema and Catalog exercised: five SysAdmin display kinds, fixed UUIDs, deterministic file roundtrip, invalid UUID/cardinality, missing channel, incompatible candidates, corrupted layouts. SysInspect remains UI-only according to current schema. No Qt geometry or actual widget admission tested; Qt integration BLOCKED. No dashboard production changes.

### CI preparation

Inactive proposal `ci/support-regression.workflow.yml`: manual dispatch, contents read, no persisted checkout credentials, 10-minute job timeout, pinned Python 3.12.14, stdlib-only support scope, report/log retention even on failure. YAML parsed with available PyYAML and policy assertions passed. Actual workflow execution NOT_RUN; review action version pins and hosted runner availability before authorization. No root workflow, secrets, billing or permission changes.

## Sprint 02 consolidated support regression — 2026-12-15

Tested code revision: e76d844b1a28fe8bce705dfa730678023fa10228. Recursive GitHub tree (839 entries, not truncated)
verified all 38 materialized Python/DBC source blobs, zero mismatches; all 13 test modules
selected by the standalone runner's discovery patterns were included. This is the complete
selected support/evidence suite at that revision, not a complete repository checkout.
Python 3.13.5, Linux x86_64/glibc 2.41. Actual command from materialized VCLP:

`python -B ci/run_support.py --out /tmp/vclp2/consolidated3 --declared-base e76d844b1a28fe8bce705dfa730678023fa10228`

- Evidence: 24 PASS, 0 FAIL, 0 SKIP; worker exit 0; 27.651657 s.
  Log SHA-256 `2b4f5ae1dd1c2d45fe1cb18ca8d7558c4a52ca9090f20fd5d91000c41e2c2760`.
- Support: 63 PASS, 0 FAIL, 0 SKIP; worker exit 0; 5.491566 s.
  Log SHA-256 `29e8a9d8aa76448bacc7aac22fc1f4ee3ebc7a81bbe41be6309049853ee147d2`.
- Total: 87 PASS (41 new Sprint 02 tests, 44 prior support/evidence tests, 2 original evidence tests).
  Observed suite status PASS; overall runner BLOCKED, exit 2, because source identity is partial materialization.
  Report SHA-256 `43609b890007059b8d6bd0f7154c0aa7b8d8c6e12f1cd568c73db1c269088699`.
  Report and log hashes verified locally; report and both logs retained in downloadable evidence archive.

An earlier consolidated invocation completed both workers but the outer container command timed out
before report creation; rerun produced the report above and printed exit 2. Pinned Python 3.12.14,
full FL08 and plan validator remain NOT_RUN; Qt integration BLOCKED (PySide6 unavailable).
Physical SN01 bench NOT_RUN. DS-R01 source-level fix implemented and unit-tested; central review
closure awaits pinned regression. No hardware drivers, CAN transmission, physical WCET/G2/G4
qualification or new admission authority. DS07 external capture adapter still needs actual hardware
export and validated clock provenance. Frame comparison reports multiset differences, not proof
of physical loss cause; source files must be immutable during analysis. Actual Qt widget admission
and real diagnostics profile integration remain pending. DS04 remains blocked on MDF dependencies.

Central HEAD unchanged at 732e1794c3ba795148841adc1a26a1762ca47123; before this status-only commit
support is 14 ahead / 0 behind, 24 changed paths all under VCLP. Only existing file modified is
ci/run_fl08.py. Function Library integration and development have no ahead files; vehicle engineering
54 ahead-side changed files, zero path overlap. No merge, active CI workflow, secrets, runner billing
or permissions changes. FL01–FL07 frozen, FL08 HOST INTEGRATION COMPLETE, R05 closed, Python default recorder unchanged.

## Sprint 03 — checkout identity hardening

Central advanced to 6670e9d25f6623b119ba65f317c050899108ff37 (4 commits ahead of common base; 18 paths, no overlap with existing support changes). Support starts at c51676e077c7bcc282e74ad272b1b84fa41914fe. No integration merge performed. Source identity now checks repository root, repository-wide dirtiness, sparse/partial/shallow checkout indicators, nonordinary index flags, missing indexed paths and declared revision. Rechecks commit and clean state after test execution. Does not establish remote provenance on its own. Local Python 3.13.5 / Git 2.47.3: `python -B -m unittest discover -s tests/support -p test_support_source.py -v`: six passed, zero fail/skip, exit 0 (0.397 s). Real temporary Git repositories exercised; initial test revealed relative ls-files paths, corrected with --full-name. Full support regression and pinned interpreter NOT_RUN; local checkout still blocked by GitHub DNS. Root workflow and runner usage not authorized yet.

### CI enablement proposal and host preparation

Updated inactive workflow with support-only push trigger, exact event SHA, full history, Python 3.12.14, read-only permissions, immutable action commit references resolved through upstream Git refs, plan/policy steps and retained evidence. Local PyYAML 6.0.3 structural checks PASS. Host preparation documents separate pinned venvs, GCC/G++/ld/Rust, XCPlite source and binary-profile checks, CDF DTD and offscreen Qt. Actual dependency provisioning and Actions execution NOT_RUN; user authorization for root changes/runner usage pending; no claim that connector can write workflow paths until an authorized attempt. Full pinned host regression remains BLOCKED.

### SN01 device support snapshot

Added ci/device_support.py: offline JSON mapping of existing Engineering command results, or existing loopback Client reader with credential file. Read-only calls identify/system-status/diagnostics/deploy-status/dataset-list/record-status; identity recheck, no atomic snapshot claim. Production SystemCore profile defines channels, existing ICD-06 TimeStatus and CoreEvent V1 encoder validate time/event data. Unknown providers and invalid placeholders become null, valid zeros retained; credentials, endpoints, named datasets and arbitrary remote messages excluded. Offline fault_events accepts existing record_v1 hex entries; no live fault stream invented. Five tests PASS, Python 3.13.5, exit 0 (0.005 s), command `python -B -m unittest discover -s tests/support -p test_device_support.py -v`. Tested actual CoreEvent and TimeStatus blobs; minimal explicitly injected synthetic diagnostic profile and client fixture, not a live owner or full production profile. Actual loopback/physical collection and external export binding NOT_RUN.

### DS09b — read-only deployment preflight

`ci/inspect_bundle.py MANIFEST --profile PROFILE` compares existing declared host target hardware/Catalog/ABI, optional manifest allowlist and component sizes, and emits structured missing/corrupt/reference/mismatch diagnostics. Extracted the exact existing compatibility predicate into services/deployment/manifest.py:compatibility_issues and reused it in authoritative admit_deployment, preserving existing denial message and conditions. No authentication/resource/activation authority added; `NO_STATIC_MISMATCH_FOUND` is not admission. Four tests PASS, Python 3.13.5, exit 0 (0.007 s), `python -B -m unittest discover -s tests/support -p test_bundle_preflight.py -v`. Original manifest, inspector and deployment_review blobs matched before edits. Actual local files hashed; mismatch admission rejection exercised; complete native deployment integration NOT_RUN.

### DS04a — session artifact inspection

Added ci/inspect_session.py using authoritative open_session, scan_probe_session, verified_file and Session.dataset; metadata/manifest/segment integrity independent of MDF libraries. Moved only writer-probe import into commit_probe_segment; real writer/commit logic unchanged. Inspect missing/corrupt/orphan/open segments, sequence and retention semantics, explicit writer loss spans, hash-bound plans/dataset/deployment artifacts. Native calibration resolver reused when Catalog provided; otherwise BLOCKED_NO_CATALOG. Optional --read-mdf invokes real independent mdfreader; unavailable locally, explicitly BLOCKED_MISSING_MDFREADER. Six metadata tests PASS, Python 3.13.5, exit 0 (0.021 s), `python -B -m unittest discover -s tests/support -p test_session_integrity.py -v`. Opaque byte fixtures test metadata only, never MDF contents; actual native calibration resolver, MDF writer/readback and physical session NOT_RUN. Original session_probe/library blobs matched before edits. Python recorder remains default.

### Multimedia timing fixtures

Reviewed ICD-06/08/10 and VPE AR06/system architecture. Added only synthetic timing vectors against existing ClockMapping/TimeStatus: GNSS 20 Hz with independent UTC validity, IMU 1 kHz, video 60 Hz with fixture-only 90 kHz PTS, exact integer ns beyond 2^53, explicit sequence holes, holdover/epoch transition, quality/uncertainty preservation and separate clock domains. Four tests PASS (Python 3.13.5, 0.001 s): `python -B -m unittest discover -s tests/support -p test_media_time_fixtures.py -v`. No media serialization, sensor or plant model, driver, actual camera synchronization or G7 qualification.


## Sprint 03 consolidated evidence and review boundary

Code revision 25d22bb9b1ad212e1d7aa1bb3730257d4c7210e5; final status-only commit follows.
Command: `python -B ci/run_support.py --out /tmp/s3-evidence --declared-base 25d22bb9b1ad212e1d7aa1bb3730257d4c7210e5` from materialized VCLP.
Python 3.13.5 Linux x86_64/glibc 2.41. Evidence worker 2 PASS, 0 FAIL/SKIP, exit 0, 1.323733 s. Support worker 36 PASS, 0 FAIL/SKIP, exit 0, 3.850765 s. Total 38 PASS, including 25 new and 13 prior tests. Only 8 of 18 selected test modules locally present; not a rerun of all Sprint 02 tests.
All 22 locally materialized source/test/CI files matched the non-truncated remote Git tree; zero mismatches. Report lists 20 Python source hashes.
Report SHA-256 7107340f55bd95d7e38c112dc6d13f7eb931bac79fa3b3dd0473d919c41745d3.
Evidence log SHA-256 dbdfac5663b8f4a24d40870534bc511bdf4510b99dcff00a318566bed5885a26.
Support log SHA-256 4c9811600d95a3b6e306d6ff42a4d345303de76491bef554672f26da690eb0a2.
Runner observed_suite_status PASS; source and source_after materialized_files; overall BLOCKED exit 2. Pinned Python 3.12.14, complete repository plan/policy, FL08, physical target NOT_RUN. Local Git HTTPS checkout blocked by DNS resolution. No qualification decision.
Inactive workflow reviewed structurally; actual runner availability and connector workflow-write permission unverified because explicit root-level workflow and runner authorization is pending. No root workflow, no Actions usage/settings/secrets changes. Full host provisioning is a runbook, not evidence of installed pinned toolchain or DTD. DS-R01/DS-R02 open until pinned full regression.
Device snapshot uses fixture client/profile; real host service and hardware export integration not run. Session metadata and reference checking exercised with opaque synthetic bytes; real MDF readback and native calibration resolver not run. Multimedia timing fixtures only; no G7 or sensor verification. No changes to frozen library, FL08 completion, R05, ABI or recorder selection.
Central advanced independently to 6670e9d25f6623b119ba65f317c050899108ff37; no merge or rebase. Review integration must include the current central revision before final qualification. Draft PR remains conditional.


## Sprint 04 — actual pinned support CI and integration review (2026-12-15)

Scope freeze observed: no additional support features. Owner explicitly authorized
only the support-branch root workflow, available hosted Ubuntu capacity (10-minute
job limit), support regression, plan/policy and evidence retrieval. No main/central
writes, repository settings, extra secrets, paid runner purchases or PR merge.

### History-preserving synchronization

- Prior support: e551c64d7c0747910ca7d082da6442e754c8c28e.
- Integrated central: 6670e9d25f6623b119ba65f317c050899108ff37.
- Common ancestor: 732e1794c3ba795148841adc1a26a1762ca47123.
- Merge commit: 02578c9d088c52f717df54a64b8250b27de2f9d9, parents in the above
  support/central order. Tree 38a86bc40dbfd8182991c94b969e474647a4d8ed.
  Three-way comparison of complete nontruncated Git trees: 18 central-only
  paths, zero conflicts, 740 expected leaves, zero actual/expected differences.
  Both histories preserved; no rebase or force update.
- Parallel coding-standard branch bea9346db1068041b77512342fffe4eb8e532235
  changes only AGENTS.md and CODING_STANDARD.md (2 commits ahead of central);
  not integrated independently. VPE/FL branches not modified.
- Current central did not modify deployment/manifest.py or session_probe.py.
  Reversing only the extracted compatibility helper / moved writer import
  reproduces each central file byte-for-byte. The existing Project Builder
  continues using DeploymentManifest.parse and references, unchanged.
  No newer central deployment behavior overwritten.
- All 88 frozen Function Library blobs match frozen a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493;
  hardware (4 leaves), firmware (2), contracts (5), SDK (92) match current
  central exactly. FL01–FL07 frozen, FL08 HOST INTEGRATION COMPLETE, R05 closed,
  Python recorder default unchanged.

### Active CI and independently inspected results

Authorized root .github/workflows/vclp-support.yml published in
ab4da93c02a956f099e02eb2e9c54cbfdce19df1 (blob 468c3b74b6ee78c8e0288ab5aa32b861b693c78c).
Push branch and job condition restrict to vclp-development-support; VCLP and
workflow path filters exclude status-only updates; concurrency cancels obsolete
runs. Immutable actions, full history, exact event SHA, read-only token,
persist-credentials false, 10-minute limit and 14-day evidence retention.
The initial proposal's runner-availability uncertainty is superseded by actual
CI execution. The connector successfully published and triggered the workflow.

| Run | Tested code | Job | Artifact ID | Result |
| --- | --- | --- | --- | --- |
| 49627869454 | ab4da93c02a956f099e02eb2e9c54cbfdce19df1 | 152840578671 | 16921316878 | success; 112 PASS, plan/policy exit 0 |
| 49628391561 | cd6d0094d12ca5c598e6ed88ed2a46b8d94bfaee | 152842426128 | 16922007395 | success; 112 PASS, plan/policy exit 0 |

Both runs on workflow ID 455561679, Ubuntu 24.04 hosted runner image
20261129.29.1, CPython 3.12.14, Git 2.56.1, Linux x86_64/glibc 2.39.
Job logs show full fetch, sparse checkout disabled, exact detached HEAD,
checkout auth removed, successfully installed Python, all qualification
steps and artifact upload successful. Node 20 actions were executed by
runner's Node 24 compatibility runtime, with deprecation warnings;
retain current immutable action pins, review upgrades separately.
No test failures required corrective changes. Review found that the FL08
outer unittest gate could accept expected failures or combined skips;
cd6d0094d12ca5c598e6ed88ed2a46b8d94bfaee rejects all non-plain-OK outcomes
and zero/missing summaries. Added negative subcases to an existing test,
not new top-level test cases. Verified by run 2.

Consolidated support baseline is exactly 112 = 24 evidence (3 modules) + 88
support (15 modules). Published source enumeration at run 1 found 112
test methods across these 18 modules. Both downloaded logs contain the same
module coverage and unique test method counts, 0 FAIL, 0 SKIP, 0 BLOCKED,
0 NOT_RUN. Run 2 worker durations 0.715745 s and 0.915877 s, exit 0 each.
Report source and source_after: exact tested SHA, mode git, empty working
tree changes/reasons. 272 Python/DBC source hashes; compared between the
two runs, the only changed source hashes are ci/run_fl08.py and
tests/support/test_fl08_support.py. Final code revision is cd6d0094d12ca5c598e6ed88ed2a46b8d94bfaee;
subsequent status-only commit is not a new tested revision.

Artifact ZIPs downloaded and SHA-256 verified against GitHub metadata/job logs:
- Run 1 ZIP 18287 bytes: 51c99fd7c746faa5ce89b6a5c1d064054f114bd3670796fae73ed4ce925ef5c5.
  support report b9bd986eaee613bf8e1f5bbf8313661a53e6c6cd39c457c00805657ffaf6a5e0.
- Run 2 ZIP 18284 bytes: 5cf6a7ab86043a2e67c9ca4f5ebe780bd67b10807d21904ab8b256ccff5f5718.
  support report 8dea650ab32b783f78e4c23e1b8ed52fb28fdd811367b7818a2dfe18aadaaa2b.
  evidence.log 3743bacf1439b0e53119bef43ef7598ac35b362726a7c961321b570aed1a991b.
  support.log 9747a5056d2c9c46be54bd63466e31dc5e38d454a80448c8b751488456079621.
  validation report 75e507713a283edca1fa60d67c115ab83c7abd5e5ee295e366640d57427b21ce.
  plan.log afde0017ad28e244235b1988697d015bc52c1d4a2e86d7b57c6c4d722c62ed3e.
  policy.log e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855.
Both archives' worker JSON and log hashes and validation SHA256SUMS matched.
Run 2 artifact expires 2026-12-29T19:32:33Z. Plan validation verifies DAG,
24 GA-002 specifications, 56 AR index entries and 14 initial-tranche
references, not implementation acceptance. Policy validator exit 0.

### Full central host regression — separate gate

Actual hosted image manifest, obtained at actions/runner-images ref
ubuntu24/20261129.29, images/ubuntu/Ubuntu2404-Readme.md blob
d8d8a04be2bed68f5856f7dcf4fe59bdb8a174bb, matches runner image version.
The default packages differ from the qualified profile:
- gcc and g++ default 4:13.2.0-7ubuntu1, not Debian 14.2.0-19;
- binutils 2.42-4ubuntu2.11, not Debian GNU ld 2.44;
- CMake 3.31.6 (image manifest), not 4.5.1;
- Rust 1.100.1, not 1.85.1;
- Ninja 1.13.2 listed (exact build suffix not checked);
- CPython 3.12.14 successfully provisioned by support CI.
These are observed image-manifest defaults, not a claim that the pins
cannot be installed in any GitHub-hosted environment. Full native
toolchain, dependency/wheel availability, Qt system libraries, XCPlite
source checkout and original ASAM CDF 2.0 DTD have not been provisioned.
No full host CI job was authorized/activated in this sprint.

Recommended reproducible alternative: a separately approved Linux x86-64
Debian qualification container/VM (including on a hosted Ubuntu runner)
with base-image digest and Debian package snapshot pinned; install exact
gcc-14/g++-14 14.2.0-19 and Debian binutils providing GNU ld 2.44; record
dpkg package versions and first-line compiler/linker output, use those
compilers explicitly (CC/CXX). Provision CPython 3.12.14 and Rust 1.85.1
from verified distributions, then use ci/support-host-preparation.md's
separate FL and MDF/Qt venv setup and ci/requirements.txt (CMake 4.5.1,
Ninja 1.13.2). Record complete image/dependency provenance and DTD SHA-256;
do not guess a base image digest or DTD source. Clone pinned XCPlite
52c3d13f96a64a144e66cdb567e86cfa95dbfb32 and use existing ci/run_fl08.py
with its exact profile and binary SHA-256
6179c4bec5ad42467d2fe3e1583974410d916312ec9f8e433b2e0276c0c98183.
Execute from complete clean checkout, out-of-tree evidence, offscreen Qt,
both central CTest configurations, frozen FL runner, all unittest suites,
admission and selective REG-14. Preserve logs, actual exit codes and
artifact hashes; separate provisioning and execution from 10-minute
support workflow. Container/VM alternative proposed, not built or tested.

DS-R01/DS-R02 remain OPEN: isolated pinned support regression is now PASS,
but their required full pinned integrated FL08 regression is NOT_RUN.
Full host and physical qualification remain NOT_RUN; no blanket product
release or real hardware, native MDF readback, connected device support,
actual media synchronization evidence is implied.

### Integration review disposition

Current 35-file PR diff consists of the authorized root workflow, support
docs, isolated CI/inspection utilities and fixtures/tests, and exactly three
modified pre-existing implementation files: ci/run_fl08.py (support suite
and nonpassing summary gate), deployment/manifest.py (same compatibility
predicate, auth/staging/resource logic retained), mdf/session_probe.py
(writer-only import made lazy; commit/scan algorithms retained).
No Project Builder, Raw CAN Monitor, SysInspect engine, hardware, FL or ABI
ownership overlap. New CI has no trigger on central or main.
Recommend keep active workflow branch-local and separately approve how to
exclude it from a future central integration or explicitly adopt an adapted
central CI workflow; do not silently merge the root file into central.
Support PR ready for conditional Development Review of scoped code/evidence;
not final full-host qualification or merge approval. Keep draft and do not merge.


## Sprint 05 — native/Engineering compatibility preparation; integrated support PASS (2026-12-15)

### Scope and implementation

- Reviewed support base f82a21d8e27a4b5d54f8461700cf7cdb2db1a3ee.
- 311fa5d3bc392c68aabbb1d24ba980cc4015a17a: explicit opt-in Linux x86_64 GNU host compatibility; matching C/C++ >= 13; default qualified compiler guard retained. Native-only FL integration option. CMake/Python/Ninja/Rust pins unchanged. Distinct compatibility report target/profile, rejected by qualified evidence validator.
- 77a685708af0ea9399e8c5ed925363689183f9f7: compatibility runner and **inactive** ci/host-compatibility.workflow.yml proposal. Existing host preset/CTest, native and FL links, REG16 native prefix and authorized capture; Engineering profile also REG16 connected MDF, existing Engineering/Calibration/Deployment/Logging/Virtual ECU suites, actual independent MDF reader, offscreen Qt. Explicit exclusions for external CDF and scoped XCPlite. Reject failed/empty/unexpected skipped suites; retain toolchain, logs, JUnit, report, binary and recording evidence. Native 10-minute and Engineering 15-minute proposed job limits, immutable actions, read-only permissions, exact checkout, support-only path filters and cancellation, 14-day retention. Actual provisioning/build/CTest/Engineering execution pending explicit extra-job authorization.
- bff762e613c3e14c639fbdb3d2205570946de9bc: record preflight and configured toolchain versions; test evidence separation and completeness, reject unexpected MDF skips; exact historical pins and Codex handoff in ci/support-host-preparation.md. New standalone compatibility command tests remain unexecuted as a standalone suite; equivalent command checks and evidence-validation subcases executed in existing pinned support CI. Existing ci/run_fl08.py unchanged from Sprint 04 (blob 69508bf368799e492bcf8cb494cc75e9859bfc34).
- Local static checks: seven compiler-guard cases using extracted CMake condition with injected fixture variables, plus workflow YAML structure and four bash syntax checks passed. Not an actual CMake configure or hosted job. Static archive SHA-256 29c4c70996d0f22cf2230da775175cb4cb4b7c4b831af5ec4ac401054ef1d75c.

### Central synchronization and integration review

History-preserving merge bcb5948de0fdad13121ea911e40b0a3291b9eec3, parents bff762e613c3e14c639fbdb3d2205570946de9bc and 5bde1406b69bfc6dc6144ffb2e40b8bef6bbef45. Complete three-way tree verification: 13 central-only paths, zero conflicts, 748 leaf entries, no mismatches. Central advanced five commits during this sprint. Includes central scheduler clear_release_history, project-device host/process/runner, CLI and network integration and connected-project tests. All 88 frozen FL blobs and central core, SDK function, hardware, firmware, contracts and Engineering blobs match central; no support production/runtime changes in this sprint. Central deployment manifest and session changes did not overlap support; existing Sprint 03 support deployment and lazy-import session changes retained. Separate coding-standard branch reviewed (bea9346db1068041b77512342fffe4eb8e532235); not merged independently. Central AGENTS unchanged; user-specified support branch isolation retained.

Central's recorded SN01 Sprint 03 pinned qualification at 53773db8b803a2626a082129c0282e3a24a31505 is historical central evidence (26 CTests with FL, 21 without, 168 Python including 39 Engineering, 53 frozen FL tests). Not a new support-branch execution or qualification transfer. New connected tests included by proposed discovery; no support claim that they passed.

### Actual authorized support CI

Workflow 455561679 unchanged (root blob 468c3b74b6ee78c8e0288ab5aa32b861b693c78c); CPython 3.12.14, 112/112 PASS on every run, no FAIL/SKIP/BLOCKED/NOT_RUN in isolated suites, plan/policy exit 0. Durations are approximate elapsed job-log timestamps, not billed runner minutes.

| Run ID | Exact tested revision | Job ID | Artifact ID | Duration |
| --- | --- | --- | --- | --- |
| 49648928872 | 311fa5d3bc392c68aabbb1d24ba980cc4015a17a | 152916018026 | 16929603546 | 18.57 s |
| 49649271595 | 77a685708af0ea9399e8c5ed925363689183f9f7 | 152917233359 | 16931680465 | 19.23 s |
| 49649848566 | bff762e613c3e14c639fbdb3d2205570946de9bc | 152919323907 | 16929249958 | 14.98 s |
| 49650663590 | bcb5948de0fdad13121ea911e40b0a3291b9eec3 | 152922234915 | 16932410505 | 18.72 s |

Final integrated artifact downloaded and independently verified: 18513 bytes, SHA-256 c95fecc3dcbbfc522f6c2ec23bbd3e2904a3afa47641dd8b813a8e171d284bb8; report cbf25e265c9c6b1e8ebfd4553fc81c4683986b773aa1b0be12156472ed66a0af. Evidence log ca9e87845be18eb2025f96ffa1e0533e5dc3c4c6f6cdbb657f8b302b78d49bf7; support log 7c324e73549daee925d4dd3d30625c44e91eefc422bb6f2e2ab3c36d36b8870e. Worker results and validation hashes match, 277 source hashes, clean exact git revision before/after, Linux x86_64 glibc 2.39. 24 evidence tests 0.665504 s, 88 support tests 0.716472 s. Artifact expiry 2026-12-29T21:23:01Z. No extra hosted job activated. Node20 action deprecation warning remains.

### Actual local native subset (separate from hosted compatibility)

Initial six existing direct C/C++ test executables passed at reviewed support base. Re-materialized central scheduler header at merge revision; all 13 native source/header blobs checked against remote tree and local Git blob hashes. Recompiled/reran six unchanged test executables on bcb5948de0fdad13121ea911e40b0a3291b9eec3: host_smoke, abi_c_cpp_reference, scheduler_host_reference, signal_store_reference, lifecycle_host_reference, native_host_app_run. Seven compilation commands, six execution commands, exit 0 each; 6 PASS, 0 FAIL, 0 COMPILE_FAIL, aggregate measured 5.813730 s. gcc/g++ -O3 -DNDEBUG, GNU C11/C++20, pthread. Signal Store output: 4194304 reserved slot bytes, 10000 publish/read pairs 849648 ns, allocation_delta=0. Local measurement, not WCET/physical qualification. Debian 13.3 x86_64 gcc/g++ Debian 14.2.0-19, GNU ld Debian 2.44 (binutils 2.44-3), CMake 3.31.6, Ninja 1.12.1, CPython 3.13.5, rustc unavailable. Partial blob-verified checkout, not complete CMake/CTest, Rust ABI, FL integration or Engineering execution. Archive vclp-sprint05-integrated-native-evidence.zip SHA-256 d29d385dcc73fa2f6fa87e176da62ce886217d70cce185ac3700e6692915be80; report 6adc96fa2d956e3a2674aadcc26226a72af4be5d4668a4f400813eca25bd8b52, logs/commands/source and binary hashes retained in downloadable session artifact.

### Exact qualification environment

Local Debian already has exact compiler/linker packages. No Docker/Podman, full clone blocked by GitHub DNS, no local pinned Python/CMake/Ninja/Rust, MDF/Qt packages, XCPlite checkout or original CDF DTD. Existing NumPy 2.3.5/SciPy 1.17.0 available; separate MDF NumPy 2.5.5 environment not available. No complete container provisioned or immutable base digest/snapshot verified. Recovered original DTD SHA-256 06f9e28e00540e1c86e2a5dec5ade6f1e39bb77d3149938205ed869b45af88c2 from three prior qualification reports, not the DTD bytes. Exact XCPlite commit 52c3d13f96a64a144e66cdb567e86cfa95dbfb32 and qualified binary SHA-256 6179c4bec5ad42467d2fe3e1583974410d916312ec9f8e433b2e0276c0c98183 preserved; rebuild identity NOT_RUN. Existing Codex paths, preflight and exact run_fl08.py execution handoff documented in ci/support-host-preparation.md; paths historical, verify before use.

### Decision

Pinned support PASS; local native subset PASS; hosted native compatibility NOT_RUN; hosted Engineering compatibility NOT_RUN; exact integrated FL08 NOT_RUN; physical NOT_RUN. DS-R01/DS-R02 OPEN. PR #2 draft, 40-file scoped diff, central ancestor, no conflicts. Conditional review only, not final integration or merge approval. Authorization required before publishing .github/workflows/vclp-host-compatibility.yml on support (native 10 min + Engineering 15 min maximum per qualifying push, up to 25 additional runner-minutes; existing support job unchanged). No central workflow authorization inferred. No repository settings, secrets, paid runners or main changes. No merge. This final status-only commit is intentionally excluded from CI; tested code revision is the merge above.
