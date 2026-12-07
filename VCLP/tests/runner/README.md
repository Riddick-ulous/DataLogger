# WP5.02 Common Test Runner

Run a trusted local manifest with
`python tests/runner/run.py manifest.json --out out/run-01 --seed 42`.
The manifest is JSON with `schema_version: 1` and a nonempty `cases`
array. A case contains a unique `id`, a `target` (host, sil, hil), and a
`command` argument array. Optional fields are `timeout_seconds` and
`skip_reason`. Commands run relative to the manifest. Each running case
gets `VCLP_TEST_SEED` and a fresh `VCLP_TEST_OUTPUT` directory. Put
deterministic artifacts there for hashing. The report distinguishes
pass, fail, skip and blocked, and contains the manifest hash, exact argv,
seed, exit status, combined output path, and artifact hashes.
It also records the runner Git commit and host Python/platform versions.

Exit 1 signals any failed case. Exit 2 signals any blocked case, no
passing cases, or invalid input. Exit 0 requires at least one pass and
no failed or blocked cases. HiL remains blocked until a verified fixture
adapter and its hardware prerequisites are available.
