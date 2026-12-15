# Support branch CI admission and full host preparation

The inactive `support-regression.workflow.yml` is suitable for review as a root
workflow only after the owner authorizes that path and runner usage. The push
trigger is restricted to vclp-development-support; no dispatch, PR, schedule,
secrets or repository settings changes. Action commit references were resolved
against their upstream version tags. This job executes only the standard-library
support/evidence, plan and policy checks; not full FL08 or target qualification.
Hosted runner availability and installation of CPython 3.12.14 are unverified.

## Reproduce the pinned full host regression

Use a clean complete Linux x86-64 checkout of the intended revision, with output
and venv directories outside Git. The existing CI README and run_fl08.py own
qualification. The XCPlite profile requires Debian GCC/G++ 14.2.0-19 (14.2.0),
GNU ld 2.44, CMake 4.5.1 and the exact flags/generator in run_fl08.py. A generic
Ubuntu runner is not evidence that these exact packages or binary match.
Provision Rust 1.85.1, CPython 3.12.14 and the qualified compiler/linker first.
Provide the original ASAM CDF 2.0 DTD locally; do not substitute a different DTD.
Record its origin and SHA-256. No download source/hash is asserted here.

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
sha256sum "$CDF_DTD"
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
