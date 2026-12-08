# WP3.08 — XCP/A2L/CDF candidate evaluation

`xcp_mapping.py` now exports a deterministic, derived virtual-address map
with the Catalog SHA-256, deployment generation, capability flags and a map
hash. Reordering source declarations leaves the export unchanged; changing a
Catalog object changes the hash. This is a host PoC input for future A2L
generation, not an independent semantic model or an XCP endpoint. No VCLP
scalar/DAQ/calibration interoperability is claimed by this map test.

XCPlite was evaluated at upstream commit
`52c3d13f96a64a144e66cdb567e86cfa95dbfb32` from
<https://github.com/vectorgrp/XCPlite>. Its repository `LICENSE` declares
MIT. The checkout and build were kept outside this repository; no XCPlite
source or binary is vendored or linked into VCLP.

On Linux x86_64 with GCC 14.2.0, CMake 4.5.1 and Ninja 1.13.2:

```sh
git clone --depth 1 https://github.com/vectorgrp/XCPlite.git /workspace/.vclp-xcplite
git -C /workspace/.vclp-xcplite rev-parse HEAD
cmake -S /workspace/.vclp-xcplite -B /workspace/.vclp-xcplite-build -G Ninja -DXCPLITE_BUILD_TESTS=ON -DCMAKE_BUILD_TYPE=Release
cmake --build /workspace/.vclp-xcplite-build
ctest --test-dir /workspace/.vclp-xcplite-build --output-on-failure
```

The upstream build and **21/21** registered tests passed on 2026-12-06.
Its A2L tool test was **not registered** because `a2ltool` was absent.
The pinned Rust `xcpclient` 4.2.0 candidate from the same commit requires an
isolated Rust 1.90.0 toolchain: the VCLP-pinned Rust 1.85.1 build fails on
locked dependency minimum versions. The isolated release build and binary
version check and its 85/85 unit tests passed; see the
[evaluation](../../architecture/verification/WP3.08-xcpclient-evaluation.md).
An upstream-only localhost run against `c_demo` exercised DAQ, A2L upload,
scalar calibration and RAM/FLASH page switching; seven optional task-counter
objects were unavailable. Curve/map, CDF and VCLP-runtime interoperability
remain open. The evaluation retains the exact client log.
This establishes build feasibility for a host candidate, not STD-001–004:
there is no integrated external reference client, DAQ load,
scalar/curve/map page-switch evaluation, CDF roundtrip or ARM port yet.
VCLP calibration writes must still pass the native validation/transaction
engine; raw A7 memory writes are forbidden by ICD-07. The candidate must
not become a second authoritative data model.

`xcp_mapping.py` is a host-only mapping probe over the existing Catalog. It
assigns nonzero virtual addresses from Catalog handles, binds them to a
generation/hash, and rejects unmapped, stale, hash-mismatched or capability-incompatible
access. It does **not** read or write values, grant memory access, implement
DAQ, or claim STD-002. Run its unit test via `standards_mapping_probe` in the
normal host CTest suite.
