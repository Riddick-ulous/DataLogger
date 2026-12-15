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
