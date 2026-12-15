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
