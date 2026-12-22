# WP3.08 — XCP/A2L/CDF candidate evaluation

## Proposed XCP calibration transaction profile (approval pending)

The qualified XCPlite endpoint remains read-only. The local
`CalibrationDraft` adapter accepts complete typed elements for Catalog
virtual object addresses and bounded scalar, curve-axis, map-axis and
cell operations. An authorized session must name the exact Working
Calibration revision, Catalog generation/hash and current deployment/RT
incarnations. A draft can stage at most 128 distinct edits through the
existing Engineering Session and Calibration journal. Staging produces
a candidate identity and leaves native parameter banks untouched.

| Phase | Proposed behavior |
| --- | --- |
| Identify and authenticate | Select an explicit write profile only after session authorization and admitted Catalog/A2L and deployment/boot proofs. Keep discovery and read-only DAQ permissions independent. |
| Begin and transfer | Bind one bounded scratch draft to the session, complete edit count and base revision. Derive writable objects from the Catalog. Map accepted structured cells and axes explicitly. Reject unknown addresses, invalid widths, partial elements, ambiguous offsets, duplicates and over-budget transfers. |
| Stage | Validate typed values and shape through the canonical Dataset and existing patch materializer. A complete draft stages an immutable candidate. Conflict and stale-revision responses require a fresh authorized base. Concurrent sessions own separate drafts and use the existing Calibration owner, which serializes activation. |
| Schedule and activate | Reserve the existing distributed coordinator's prepare/arm boundary using admitted clocks and exact participant incarnations. Verify the resulting Dataset revision on every native participant. Confirm application only after durable transaction and native readback agree. |
| Abort and reconcile | Discard incomplete or disconnected drafts before staging. Abort reversible staged/prepared work through the existing transaction owner. Preserve IN_DOUBT for lost authority after arm or application; reconcile from available native evidence, never by retrying a byte write. |

The network binding, authentication profile and protocol response
mapping require approval. One candidate is a capability-negotiated
explicit stage/apply/status transaction where a transfer acknowledgement
means that scratch accepted the element. Conventional commands whose
positive responses imply immediate active-memory or page mutation remain
denied. A client without transaction support retains read-only DAQ.
No direct active-bank addresses, write-enabled XCPlite callbacks or
remote execution admission are introduced by this adapter.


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
