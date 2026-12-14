# Scoped XCPlite host integration

Pin: `52c3d13f96a64a144e66cdb567e86cfa95dbfb32`. XCPlite is MIT licensed.
The source is not vendored. The export retains the upstream LICENSE.

From VCLP with the pinned host toolchain:

```sh
python third_party/xcplite/prepare_readonly.py /path/to/xcplite /tmp/vclp-xcp-scoped
cmake -S /tmp/vclp-xcp-scoped -B /tmp/vclp-xcp-build -DBUILD_SHARED_LIBS=ON -DCMAKE_BUILD_TYPE=Release
cmake --build /tmp/vclp-xcp-build
VCLP_SCOPED_XCPLITE=/tmp/vclp-xcp-build/libxcplite.so python -m unittest discover -s tests/mdf -p test_xcp_scoped_network.py -v
```

The test adapter is opt-in and binds UDP loopback only. Its supported command
set covers session/connect, identity, A2L upload, exact scalar upload and
bounded DAQ configuration, start/stop and emit. The scoped profile admits up to
8 lists and 8 ODTs per list. The
artifact is deterministic A2L from the same Catalog as the gate. Its backing
buffer is immutable for one isolated deployment and server lifecycle. Raw
addresses, write commands and alternate artifact types are denied. DAQ
copies all admitted ODTs for a list from one pinned observation before queueing.
The bounded transport can drop individual DTOs under overload. The loopback test
verifies two lists with three ODTs from the same commit.

A session is tied to one Catalog generation and boot. Retiring the admitted
measurement revokes scalar reads and prevents further DTO publication.
Deployment/boot changes require transport teardown and a newly initialized
server process. Wider LAN deployment, source retirement under transport
concurrency, ASAM parser and independently maintained client compatibility,
and sustained DAQ workload acceptance are outside this loopback evidence.

## Reproducing the multi-ODT qualification build

Run the commands above with fresh, distinct source and build directories.
The preparation tool restores the mixed line endings of the qualified
`xcpappl.c` hunk after a clean Git checkout and verifies the exact patch
SHA-256 before applying it. Record `sha256sum /path/to/build/libxcplite.so`
alongside the regression output. The checked-out patch may have the
LF-normalized SHA-256 `f8ed611b630c200562104097fb9bab3c9a16ddefb95d9c9c78739eeeae8efff3`.
For the full suite, set `VCLP_SCOPED_XCPLITE` to that fresh library and run
`python -m unittest discover -s tests/mdf` with the MDF test dependencies.

The admitted FL08 Linux x86-64 profile uses Debian GCC 14.2.0-19 and GNU ld
2.44 from Debian, CMake 4.5.1 with the Unix Makefiles generator,
`BUILD_SHARED_LIBS=ON`, `CMAKE_BUILD_TYPE=Release`, the default XCPlite
configuration and flags `-O2 -DNDEBUG -std=c11 -fPIC -pedantic -Wall`.
Patch revision `2be3e5cd70c63b655ded8bfa0adab7dcb902d124` had SHA-256
`926458deb787d660e4d2c2d90094834845827a202692113d945062f350f8bdfa`.
The fresh artifact had SHA-256
`6179c4bec5ad42467d2fe3e1583974410d916312ec9f8e433b2e0276c0c98183`,
matching the prior distributed build. All 31 MDF tests passed.
`ci/run_fl08.py` checks this hash for the admitted profile. Builds from other
profiles remain `UNQUALIFIED` and need independent evidence.

The older blockers-final and scoped-repro libraries both had SHA-256
`41539cd7b0f9565c83750d1beaaaba761d41ac73ac801b8df810d93993e77632`.
Their retained source exports differ from the distributed export in
`src/xcplite.c`: they explicitly require one ODT per DAQ list. The
multi-ODT regression requests three ODTs, so ALLOC_ODT returns
CRC_DAQ_CONFIG. The current patch admits 1–8 ODTs per list and stages
the list's data from one pinned observation before enqueueing.
