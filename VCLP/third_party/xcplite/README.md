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
