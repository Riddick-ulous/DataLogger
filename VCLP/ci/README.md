# Host build and CI

Provision CPython 3.12.14 and GCC 14.2.0 on Linux, or CPython 3.12.14
and MSVC 19.44.35207 on Windows. Run Windows commands from a Developer
PowerShell for that toolset. These are development pins, independent
of the future target SDK. For the Rust layout acceptance test, install the
native Rust 1.85.1 toolchain (on Windows, the MSVC variant) and make its
`rustc` available on PATH. The test shows SKIP when rustc is absent.
From VCLP:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r ci/requirements.txt
python ci/run_host.py
```

On Windows use `./.venv/Scripts/Activate.ps1` for activation. The runner
recreates its own `build/host` tree and emits `out/host/report.json` and
`out/host/ctest.xml`. A CI job should run it in a clean checkout and
archive both files. GitHub Actions discovers workflows from the
repository root, outside the VCLP scope, so this is a CI entry point
for a provisioned Linux/Windows matrix.
The JSON report lists each JUnit test as pass/fail/skip and records SHA-256
for the JUnit output and every built host reference executable, including
the Signal Store. On a failed CTest run, available JUnit results and
artifact hashes remain in the failure report.

The dependency scan checks direct C/C++ includes and literal core source
paths. Introduce explicit target dependency checks when the corresponding
CMake targets are defined. Product SBOM and target release remain separate
from the inventory check and host smoke test.
# MDF PoC evidence

After installing `mdf-poc-requirements.txt` in an isolated Python environment,
run `python ci/run_mdf.py` from `VCLP/`. It executes the MDF interoperability
suite and writes `out/mdf/tests.json` with individual pass/fail/error/skip
results, source commit, working-tree changes and pinned library versions.
The host build runner does not silently skip MDF checks when these separate
libraries are absent.
If the pinned libraries are missing, the MDF runner exits nonzero and still
records per-case import errors, diagnostics and `null` dependency versions.

## FL08 integration qualification

Use the pinned central host toolchain on Linux. Provision the interpreters
separately because the FL03–FL07 oracles and MDF use different NumPy pins.
Install `sdk/functions/requirements-fl03.txt` in the Function Library
environment. Install `ci/mdf-poc-requirements.txt` and
`engineering/ui/requirements.txt` in the MDF environment.

```sh
python ci/run_fl08.py --out /path/outside/repository/fl08 \
  --fl-python /path/to/fl-env/bin/python --mdf-python /path/to/mdf-env/bin/python \
  --xcplite /path/to/pinned/XCPlite --cdf-dtd /path/to/cdf_v2.0.0.sl.dtd
```

The runner operates on the committed HEAD in a disposable checkout. It
invokes the published FL01–FL07 Evidence Runner and executes two clean central
host builds. One explicitly disables the optional Function Library. The other
enables REG-16 and the link probes and must also run every test from the
disabled build. The runner retains the disabled build's report and JUnit results
separately. It also executes the existing unittest suites, resource admission
check and selective REG-14. Keep its JSON, command logs and verified sessions
together. The functional checks compare exact
observations and identities. The writer queue peak is a per-run measurement
that can change with host scheduling.

The runner admits the qualified Linux x86-64 XCPlite profile documented in
[`third_party/xcplite/README.md`](../third_party/xcplite/README.md) and checks
the rebuilt shared library against the reference SHA-256 before any test
uses it. A hash mismatch fails qualification. A different toolchain or
configuration is reported separately as `UNQUALIFIED` with the observed
build profile and binary hash.

