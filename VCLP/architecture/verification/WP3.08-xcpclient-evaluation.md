# WP3.08 pinned reference-client build evaluation

Candidate: XCPlite upstream commit `52c3d13f96a64a144e66cdb567e86cfa95dbfb32`,
`tools/xcpclient` version 4.2.0, lockfile SHA-256
`37a4a76eb75824152584fb4637c896c58bf5abc0c230f09f6d99313ae8ac84ef`.
The checkout, toolchains and binaries are outside VCLP and are not linked into
the product.

From the external `tools/xcpclient` checkout:

```sh
PATH=/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo cargo build --locked --release
PATH=/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo cargo +1.90.0 build --locked --release
PATH=/workspace/.vclp-cargo/bin:$PATH RUSTUP_HOME=/workspace/.vclp-rustup CARGO_HOME=/workspace/.vclp-cargo cargo +1.90.0 test --locked --release
```

The first command failed: Rust 1.85.1 is below the locked minimum for
`a2lfile` 3.5.1 and `a2lmacros` 3.5.0 (1.88), `gimli` 0.34.0 (1.88), and
`xcp_registry` 0.1.0 / `xcp_registry_derive` 0.1.0 (1.90). Rust 1.90.0 was
installed as an isolated candidate toolchain; the pinned VCLP host toolchain
was not changed.

The second command completed successfully in 1m35s. The resulting binary
reported `xcpclient 4.2.0`; its `--help` command completed. No server/client
interoperability test was executed against VCLP because the VCLP XCP runtime
and calibration transaction adapter do not yet exist.
The isolated upstream client test suite passed **85/85** tests (plus zero doc
tests). Exact [build](WP3.08-xcpclient-build-linux.log) and
[test](WP3.08-xcpclient-tests-linux.log) logs are retained. Its DAQ and A2L
unit tests validate that candidate's internals only.

The xcpclient manifest declares MIT. The inspected `a2lfile` 3.5.1 and
`xcp_registry` 0.1.0 manifests declare `MIT OR Apache-2.0`. A complete
transitive license review remains necessary before product inclusion.

This build is a tool feasibility check, not an XCP/A2L/CDF interoperability
pass. No VCLP runtime, DAQ, page switch, native calibration transaction or
foreign client session is validated here.

## Upstream-only localhost interoperability

The upstream `cpp_demo` server was built with `XCPLITE_BUILD_EXAMPLES=ON` and
run on localhost UDP port 5555. The client was invoked from the upstream root
so that its A2L include `XCP_104.aml` was available:

```sh
/workspace/.vclp-xcplite-examples-build/cpp_demo
/workspace/.vclp-xcplite/tools/xcpclient/target/release/xcpclient --dest-addr 127.0.0.1 --port 5555 --udp --test --time 2 --yes
```

The first client attempt from `/workspace` exited 101: the uploaded A2L
included `XCP_104.aml`, which was absent there. The retry from the upstream
root exited 0 and uploaded/parsed an A2L with 26 instances, three events and
four calibration segments. DAQ ran for about 10 s with 9,329 events and
reported zero packet loss and counter errors. Exact output is retained in the
[interop log](WP3.08-upstream-interop-linux.log). The client warned that seven
task-counter measurements could not be created. Its calibration checks then
reported missing `params.*` characteristics and said those checks were not
executed, despite printing “Calibration test passed.” Calibration and
page-switch interoperability are therefore **not verified**. These results
come from the upstream demo on localhost, not VCLP or target hardware.

A second upstream-only run used the `c_demo` server, built from the same
checkout, with `XCP_104.aml` beside the client working directory. The client
exited 0, uploaded/parsed an A2L with 35 instances, one event and two
calibration segments, recorded 9,321 DAQ events in about 10 s with zero
reported packet loss/counter errors, read and wrote scalar calibration
values, switched XCP and ECU pages between RAM and FLASH, and completed its
direct/atomic calibration checks. The [exact log](WP3.08-upstream-c-demo-interop-linux.log)
also warns that seven `task_*.counter` measurement objects were unavailable;
those objects were not verified. Curve/map and CDF roundtrips were not
executed. This demonstrates the upstream toolchain's localhost behavior,
not VCLP's Catalog, transaction engine or target timing.
