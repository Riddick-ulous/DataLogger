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

