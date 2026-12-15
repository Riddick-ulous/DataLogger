# Support branch CI admission and full host preparation

The inactive `support-regression.workflow.yml` is suitable for review as a root
workflow only after the owner authorizes that path and runner usage. The push
trigger is restricted to vclp-development-support; no dispatch, PR, schedule,
secrets or repository settings changes. Action commit references were resolved
against their upstream version tags. This job executes only the standard-library
support/evidence, plan and policy checks; not full FL08 or target qualification.
Sprint 04 verified the active root support workflow and CPython 3.12.14 on hosted Ubuntu.
The inactive proposal is retained as historical review input.

## Reproduce the pinned full host regression

Use a clean complete Linux x86-64 checkout of the intended revision, with output
and venv directories outside Git. The existing CI README and run_fl08.py own
qualification. The XCPlite profile requires Debian GCC/G++ 14.2.0-19 (14.2.0),
GNU ld 2.44, CMake 4.5.1 and the exact flags/generator in run_fl08.py. A generic
Ubuntu runner is not evidence that these exact packages or binary match.
Provision Rust 1.85.1, CPython 3.12.14 and the qualified compiler/linker first.
Provide the original ASAM CDF 2.0 DTD locally; do not substitute a different DTD.
Record its origin and SHA-256. Sprint 05 recovered the exact historical DTD
hash from the published FL08 qualification reports (see below); the original
DTD bytes are not bundled.

From VCLP, with `WORK` an existing absolute directory outside the repository,
`PY` the provisioned CPython executable and `CDF_DTD` the admitted local DTD:

```sh
set -eu
"$PY" -c 'import sys; assert sys.version_info[:3] == (3, 12, 14)'
"$PY" -m venv "$WORK/fl-env"
"$PY" -m venv "$WORK/mdf-env"
"$WORK/fl-env/bin/python" -m pip install -r sdk/functions/requirements-fl03.txt
"$WORK/mdf-env/bin/python" -m pip install -r ci/requirements.txt \
  -r ci/mdf-poc-requirements.txt -r engineering/ui/requirements.txt
export PATH="$WORK/mdf-env/bin:$PATH"
export QT_QPA_PLATFORM=offscreen
export VCLP_CDF_DTD="$CDF_DTD"
# Record and compare these outputs against CI README and run_fl08.py.
gcc --version; g++ --version; ld --version; rustc --version
cmake --version; ninja --version
printf '%s  %s\n' 06f9e28e00540e1c86e2a5dec5ade6f1e39bb77d3149938205ed869b45af88c2 "$CDF_DTD" | sha256sum -c -
# Pin the existing upstream source; prepare_readonly.py verifies export/patch.
git clone https://github.com/vectorgrp/XCPlite "$WORK/xcplite"
git -C "$WORK/xcplite" checkout --detach 52c3d13f96a64a144e66cdb567e86cfa95dbfb32
test "$(git -C "$WORK/xcplite" rev-parse HEAD)" = 52c3d13f96a64a144e66cdb567e86cfa95dbfb32
"$WORK/mdf-env/bin/python" -B ci/run_fl08.py --out "$WORK/fl08" \
  --fl-python "$WORK/fl-env/bin/python" --mdf-python "$WORK/mdf-env/bin/python" \
  --xcplite "$WORK/xcplite" --cdf-dtd "$CDF_DTD"
```

Keep the two Python environments separate; their NumPy pins differ. The exact
XCPlite binary SHA-256 and profile check remain mandatory. Archive FL08 output
including reports, logs and sessions, even when it fails. Do not equate the
support-only job with FL08, and do not close DS-R01/DS-R02 until the full pinned
regression passes on an integrated revision. This preparation is not a provisioned
runner image: exact Debian packages, DTD provenance, available Python wheels and
Qt system libraries must be verified before enabling the full host job.


## Sprint 05: compatibility and exact-profile separation

The proposed `ci/host-compatibility.workflow.yml` is inactive and requires
separate approval for publication at `.github/workflows/vclp-host-compatibility.yml`.
It requests two hosted Ubuntu jobs: native (10 min max) and Engineering (15 min
max). It does not modify the active support-only workflow. Both use the same
host preset and `ci/run_host.py`; the explicit `--compatibility` switch admits
matching GNU C/C++ >=13 on Linux x86_64 only. The existing default compiler
admission, CMake/Python/Ninja/Rust pins and all production source semantics
remain unchanged. The native job enables FL link probes and native/authorized
REG16 but not connected MDF. The Engineering job provisions existing MDF and
Qt pins, enables connected REG16, runs Engineering/Calibration/Deployment/
Logging/Virtual ECU suites, and requires actual independent MDF readback.
External CDF schema and scoped XCPlite are explicitly outside this compatibility
scope. All configured CTests must execute without CTest skip/failure; the
external CDF unittest inside CTest is not a DTD qualification claim. The MDF
suite admits only the existing explicit external-XCPlite skip. Nonzero/skip/
zero-test applicable suite results are not success. Compatibility evidence is
labeled separately and rejected by the original host evidence validator.
Neither job qualifies FL08 or target hardware.

### Exact environment investigation

The local available Debian 13.3 (trixie) environment has exact Debian
gcc-14=14.2.0-19, g++-14=14.2.0-19 and binutils=2.44-3, providing the same
compiler first lines and GNU ld 2.44 as the original qualification. It lacks
Docker/Podman, CPython 3.12.14 (3.13.5 available), CMake 4.5.1 (3.31.6),
Ninja 1.13.2 qualified build (1.12.1), rustc 1.85.1, original DTD, XCPlite
checkout, MDF/Qt packages and network access to clone GitHub. Thus no full
qualification was attempted with substituted dependencies.

For a reproducible Debian container, resolve an immutable Debian 13.3 image
digest and package snapshot containing the exact GCC/G++/binutils versions
above before committing a recipe. A tag alone is not a pin. Record dpkg-query
and compiler/linker versions; provision the existing Python/CMake/Ninja/Rust
and two separate venv pins, with verified distribution hashes. The local
Debian package match is evidence for the compiler/linker availability, not
evidence of a built container. The snapshot, image digest, package/wheel
availability and rebuilt XCPlite hash remain unverified. No new qualification
standard is proposed.

### Existing qualified Codex environment handoff

The published `architecture/verification/function_library/fl08-post-merge-qualification.json`
(blob 8384b2f2c03912e32f9f9a92cfa5f6dba76a9d6b) proves the previous qualified
environment used /workspace/DataLogger, /workspace/.vclp-poc-venv/bin/python,
and /workspace/.vclp-xcplite, with temporary FL venv in /dev/shm. These are
historical paths; verify availability, do not assume they still exist.
All three historical qualification reports contain original DTD SHA-256
`06f9e28e00540e1c86e2a5dec5ade6f1e39bb77d3149938205ed869b45af88c2`
and XCPlite binary SHA-256
`6179c4bec5ad42467d2fe3e1583974410d916312ec9f8e433b2e0276c0c98183`.
Recover the actual original DTD from the existing environment or approved
ASAM source; do not fabricate it or accept a different hash.

Run in the existing qualified Codex environment, not this partial checkout.
Set REV to the reviewed support commit and CDF_DTD to the original local
file. This handoff is a command sequence, not executed evidence.

```sh
set -eu
: "${REV:?reviewed support SHA required}"
: "${CDF_DTD:?original ASAM DTD path required}"
MDF_PY=/workspace/.vclp-poc-venv/bin/python
XCPLITE=/workspace/.vclp-xcplite
WORK=$(mktemp -d /dev/shm/vclp-support-fl08.XXXXXX)
export PATH="$(dirname "$MDF_PY"):$PATH"
export QT_QPA_PLATFORM=offscreen
export CC=gcc CXX=g++
test "$(gcc --version | head -1)" = 'gcc (Debian 14.2.0-19) 14.2.0'
test "$(g++ --version | head -1)" = 'g++ (Debian 14.2.0-19) 14.2.0'
test "$(ld --version | head -1)" = 'GNU ld (GNU Binutils for Debian) 2.44'
test "$(cmake --version | head -1)" = 'cmake version 4.5.1'
test "$(ninja --version)" = '1.13.2.git.kitware.jobserver-pipe-1'
test "$(rustc --version)" = 'rustc 1.85.1 (4eb161250 2025-03-15)'
"$MDF_PY" -c 'import sys; assert sys.version_info[:3] == (3, 12, 14)'
printf '%s  %s\n' 06f9e28e00540e1c86e2a5dec5ade6f1e39bb77d3149938205ed869b45af88c2 "$CDF_DTD" | sha256sum -c -
test "$(git -C "$XCPLITE" rev-parse HEAD)" = 52c3d13f96a64a144e66cdb567e86cfa95dbfb32
test -z "$(git -C "$XCPLITE" status --porcelain --untracked-files=all)"
git -C /workspace/DataLogger fetch origin vclp-development-support
git -C /workspace/DataLogger worktree add --detach "$WORK/checkout" "$REV"
cd "$WORK/checkout/VCLP"
test "$(git rev-parse HEAD)" = "$REV"
test -z "$(git status --porcelain --untracked-files=all)"
"$MDF_PY" -m venv "$WORK/fl"
"$WORK/fl/bin/python" -m pip install -r sdk/functions/requirements-fl03.txt
"$MDF_PY" -B ci/run_fl08.py --out "$WORK/qualification" \
  --fl-python "$WORK/fl/bin/python" --mdf-python "$MDF_PY" \
  --xcplite "$XCPLITE" --cdf-dtd "$CDF_DTD"
```

Archive the original qualification directory including the exact revision,
report, CTest/unittest logs, resource checks and REG16 recording. A failed
preflight or binary identity mismatch is not a compatibility waiver.
Do not close DS-R01/02 from the separate host compatibility profile.
